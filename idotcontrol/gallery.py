"""Saved pictures and drawings: the files lie next to the settings file, which holds the list of them.

Pictures are kept as they were uploaded, so that fit, contrast and colours can still be changed later.
Drawings are kept as JSON: {"width", "height", "duration", "frames": [raw RGB as base64]}.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import uuid
from typing import Any

from PIL import Image

from . import render
from .system import Settings

KINDS = ("picture", "drawing")
MAX_SAVED = 100
MAX_NAME = 40
THUMBNAIL = (64, 64)

Entry = dict[str, str]


class Gallery:
    """Works with the files directly; call it from a thread where waiting for the disk matters."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._folder = settings.path.parent / "pictures" if settings.path else None
        self._memory: dict[str, bytes] = {}
        """Contents when the settings are not kept in a file either."""

    @property
    def entries(self) -> list[Entry]:
        """All saved items as {"id", "name", "kind"}, oldest first."""
        return self._settings.values.get("saved", [])

    def save(self, name: str, kind: str, data: bytes) -> str:
        """Store an item and return its id. An item of the same kind and name is replaced."""
        name = name.strip()
        if not 1 <= len(name) <= MAX_NAME:
            raise ValueError(f"Please enter a name of up to {MAX_NAME} characters")
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        _first_frame(kind, data)  # Refuses what could not be shown later.
        replaced = [each for each in self.entries if (each["name"], each["kind"]) == (name, kind)]
        kept = [each for each in self.entries if each not in replaced]
        if len(kept) >= MAX_SAVED:
            raise ValueError(f"No more than {MAX_SAVED} pictures and drawings can be saved")
        # A new id for every version, so that browsers may keep what they loaded under an id for good.
        new = uuid.uuid4().hex
        # The list changes last: a crash in between leaves an unused file, but never an entry without one.
        self._write(new, data)
        self._settings.set("saved", [*kept, {"id": new, "name": name, "kind": kind}])
        for each in replaced:
            self._remove(each["id"])
        return new

    def read(self, wanted: str) -> bytes:
        self._entry(wanted)
        if self._folder is None:
            return self._memory[wanted]
        try:
            return (self._folder / wanted).read_bytes()
        except FileNotFoundError as error:
            raise ValueError("The file of this picture is missing") from error

    def thumbnail(self, wanted: str) -> bytes:
        """A small PNG of the first frame."""
        image = _first_frame(self._entry(wanted)["kind"], self.read(wanted))
        file = io.BytesIO()
        image.save(file, "PNG")
        return file.getvalue()

    def delete(self, wanted: str) -> None:
        entry = self._entry(wanted)
        self._settings.set("saved", [each for each in self.entries if each != entry])
        self._remove(wanted)

    def _entry(self, wanted: str) -> Entry:
        # Only ids from the list ever become part of a path.
        for each in self.entries:
            if each["id"] == wanted:
                return each
        raise ValueError("This picture is not saved any more")

    def _write(self, name: str, data: bytes) -> None:
        if self._folder is None:
            self._memory[name] = data
            return
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / name).write_bytes(data)

    def _remove(self, name: str) -> None:
        if self._folder is None:
            self._memory.pop(name, None)
        else:
            (self._folder / name).unlink(missing_ok=True)


def _first_frame(kind: str, data: bytes) -> Image.Image:
    if kind == "picture":
        return render.load_media(data, THUMBNAIL, "contain", False)[0].image
    size, frames = _parse_drawing(data)
    return render.fit_image(Image.frombytes("RGB", size, frames[0]), THUMBNAIL, "contain", True)


def _parse_drawing(data: bytes) -> tuple[render.Size, list[bytes]]:
    try:
        content: Any = json.loads(data)
        size = content["width"], content["height"]
        frames = [base64.b64decode(each, validate=True) for each in content["frames"]]
        valid = (
            all(type(each) is int and 1 <= each <= 128 for each in size)
            and type(content["duration"]) is int
            and 20 <= content["duration"] <= 10_000
            and 1 <= len(frames) <= render.MAX_FRAMES
            and all(len(each) == size[0] * size[1] * 3 for each in frames)
        )
    except (ValueError, KeyError, TypeError, binascii.Error) as error:
        raise ValueError("This drawing cannot be read") from error
    if not valid:
        raise ValueError("This drawing cannot be read")
    return size, frames
