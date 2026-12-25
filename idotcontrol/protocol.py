"""Byte-level protocol of the iDotMatrix displays.

Pure functions only: no Bluetooth, no state. Where the published sources disagree, the variant that was
verified on real hardware is used; docs/protocol-notes.md records each such decision.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

SERVICE_UUID = "000000fa-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000fa02-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000fa03-0000-1000-8000-00805f9b34fb"
NAME_PREFIXES = ("IDM-", "iDotMatrix")

CHUNK_SIZE = 4096
SLOT_COUNT = 12
SLOT_TEXT = 12
SLOT_SHOW_NOW = 13

TYPE_DIY = 0
TYPE_GIF = 1
TYPE_IMAGE = 2
TYPE_TEXT = 3

SCREEN_SIZES = {1: (16, 16), 2: (32, 8), 3: (32, 32), 4: (64, 64), 11: (64, 16)}

Colour = tuple[int, int, int]


def _checked(name: str, value: int, low: int, high: int) -> int:
    """Return value unchanged, or raise ValueError when it is outside low..high."""
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}, got {value}")
    return value


def command(opcode: int, sub: int, *args: int) -> bytes:
    """Build a short command: two length bytes, opcode, sub-opcode, arguments."""
    return struct.pack("<H", 4 + len(args)) + bytes((opcode, sub, *args))


# --- Device settings -------------------------------------------------------------------------------


def brightness(percent: int) -> bytes:
    return command(4, 0x80, _checked("brightness", percent, 5, 100))


def screen_power(on: bool) -> bytes:
    return command(7, 1, int(on))


def rotate(upside_down: bool) -> bytes:
    return command(6, 0x80, int(upside_down))


def reset() -> bytes:
    return command(3, 0x80)


def freeze() -> bytes:
    """Toggle the freeze state of the current animation."""
    return command(3, 0)


def set_time(now: datetime) -> bytes:
    """Set the clock. The device answers with its device info."""
    return command(
        1, 0x80, now.year % 100, now.month, now.day, now.isoweekday(), now.hour, now.minute, now.second
    )


def eco(enabled: bool, start: tuple[int, int], end: tuple[int, int], level: int) -> bytes:
    """Dim the display to level percent between two times of day, each given as (hour, minute)."""
    for hour, minute in (start, end):
        _checked("hour", hour, 0, 23)
        _checked("minute", minute, 0, 59)
    return command(2, 0x80, int(enabled), *start, *end, _checked("eco brightness", level, 0, 100))


# --- Built-in modes --------------------------------------------------------------------------------


def clock(style: int, show_date: bool, hour24: bool, colour: Colour) -> bytes:
    flags = _checked("clock style", style, 0, 7) | (0x80 if show_date else 0) | (0x40 if hour24 else 0)
    return command(6, 1, flags, *colour)


def countdown(mode: int, minutes: int = 0, seconds: int = 0) -> bytes:
    """Mode: 0 stop, 1 start, 2 pause, 3 resume."""
    return command(
        8,
        0x80,
        _checked("countdown mode", mode, 0, 3),
        _checked("minutes", minutes, 0, 59),
        _checked("seconds", seconds, 0, 59),
    )


def stopwatch(mode: int) -> bytes:
    """Mode: 0 reset, 1 start, 2 pause, 3 resume."""
    return command(9, 0x80, _checked("stopwatch mode", mode, 0, 3))


def scoreboard(left: int, right: int) -> bytes:
    _checked("left score", left, 0, 999)
    _checked("right score", right, 0, 999)
    return command(10, 0x80, *struct.pack("<HH", left, right))


def solid_colour(colour: Colour) -> bytes:
    return command(2, 2, *colour)


def effect(style: int, colours: Sequence[Colour]) -> bytes:
    """Built-in colour effect, styles 0 to 6 with two to seven colours."""
    _checked("effect style", style, 0, 6)
    _checked("number of colours", len(colours), 2, 7)
    body = command(3, 2, style, 90, len(colours), *(part for colour in colours for part in colour))
    # The official app writes this length rather than the real one, and the device expects it.
    return struct.pack("<H", 6 + len(colours)) + body[2:]


def music(mode: int, sensitivity: int) -> bytes:
    """React to sound with the microphone inside the display.

    The display acknowledges scenes above 4 as well, but does not change the picture. The ten scenes of the
    phone app are music_level() and music_bands(), for which the sender does the listening.
    """
    return command(
        11, 0x80, _checked("music scene", mode, 1, 4), _checked("sensitivity", sensitivity, 0, 100)
    )


def music_level(scene: int, level: int) -> bytes:
    """One step of the scenes 1 to 5 that follow the loudness, level 1 to 7. Never acknowledged."""
    return command(0, 2, _checked("level", level, 1, 7), _checked("level scene", scene, 1, 5))


def music_bands(scene: int, bands: Sequence[int]) -> bytes:
    """One step of the scenes 1 to 5 that show frequencies: eight heights, mirrored by the sender.

    Never acknowledged. The packet announces 33 bytes, but only 21 matter. The rest has to be sent as well,
    otherwise the display takes it from the next command, which is then lost.
    """
    _checked("number of bands", len(bands), 8, 8)
    for height in bands:
        _checked("band height", height, 0, 15)
    step = bytes((0x21, 0, 1, 2, _checked("band scene", scene, 1, 5) - 1, *bands, *reversed(bands)))
    return step + step[:12]


# --- Uploads ---------------------------------------------------------------------------------------


def diy_mode(on: bool, keep: bool = True) -> bytes:
    """Enter or leave the live drawing mode. Leaving without keep shows the display's own clock.

    Entering always clears: otherwise a running clock stays visible underneath.
    """
    return command(4, 1, 1 if on else 2 * int(keep))


def delete_slots(slots: Sequence[int]) -> bytes:
    for slot in slots:
        _checked("slot", slot, 0, SLOT_COUNT - 1)
    return command(2, 1, len(slots), *slots)


def diy_chunks(rgb: bytes) -> list[bytes]:
    """Frame raw RGB pixels for the live drawing mode."""
    return [
        struct.pack("<HHBI", len(part) + 9, TYPE_DIY, 2 if offset else 0, len(rgb)) + part
        for offset, part in _split(rgb)
    ]


def media_chunks(payload: bytes, kind: int, slot: int = SLOT_SHOW_NOW, seconds: int = 5) -> list[bytes]:
    """Frame a GIF file or raw RGB image. Slots 0-11 store it, slot 13 shows it at once."""
    _checked("display time", seconds, 0, 0xFFFF)
    crc = zlib.crc32(payload)
    return [
        struct.pack("<HHBIIHB", len(part) + 16, kind, 2 if offset else 0, len(payload), crc, seconds, slot)
        + part
        for offset, part in _split(payload)
    ]


def text_packet(
    cells: Sequence[bytes],
    large: bool,
    mode: int,
    speed: int,
    colour_mode: int,
    colour: Colour,
    background: Colour | None,
) -> bytes:
    """Frame text for the built-in text mode; each cell is the bitmap of one character."""
    separator = b"\x05\xff\xff\xff" if large else b"\x02\xff\xff\xff"
    payload = struct.pack("<HBB", len(cells), 0, 1)
    payload += bytes(
        (
            _checked("text mode", mode, 0, 8),
            _checked("text speed", speed, 5, 100),
            _checked("text colour mode", colour_mode, 0, 5),
            *colour,
            0 if background is None else 1,
            *(background or (0, 0, 0)),
        )
    )
    payload += b"".join(separator + cell for cell in cells)
    if len(payload) > CHUNK_SIZE:
        raise ValueError("Text is too long for the built-in text mode; use full-screen text instead")
    return media_chunks(payload, TYPE_TEXT, SLOT_TEXT, 0)[0]


def _split(data: bytes) -> list[tuple[int, bytes]]:
    if not data:
        raise ValueError("Nothing to upload")
    return [(offset, data[offset : offset + CHUNK_SIZE]) for offset in range(0, len(data), CHUNK_SIZE)]


# --- Notifications ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class DeviceInfo:
    firmware: str
    screen_type: int
    size: tuple[int, int] | None
    """None when the device reports a screen type we do not know."""
    protected: bool


def parse_device_info(data: bytes) -> DeviceInfo | None:
    """Parse the answer to set_time(), or return None if data is something else."""
    if len(data) < 9 or data[2:4] != b"\x01\x80":
        return None
    return DeviceInfo(f"{data[4]}.{data[5]:02d}", data[7], SCREEN_SIZES.get(data[7]), data[8] == 1)
