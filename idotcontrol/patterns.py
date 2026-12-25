"""Patterns made by the user: a background with clock and music elements on top.

They are drawn here and not in the browser, so that a clock keeps running when no page is open, and the
preview shows exactly what the display will show.
"""

from __future__ import annotations

import base64
import binascii
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from PIL import Image, ImageDraw

from . import pixelfont
from .system import date_pattern, format_date, weekday

TEXT_ELEMENTS = ("time", "hours", "minutes", "seconds", "date", "year", "weekday", "text")
CLOCK_ELEMENTS = (*TEXT_ELEMENTS[:-1], "progress")
DIRECTIONS = ("up", "down", "left", "right", "centre")
MAX_ELEMENTS = 20
MAX_BARS = 64

Colour = tuple[int, int, int]
Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Element:
    type: str
    x: int
    y: int
    colour: Colour
    font: str = "medium"
    text: str = ""
    width: int = 1
    height: int = 1
    colour2: Colour = (0, 0, 0)
    direction: str = "up"
    count: int = 1


@dataclass(frozen=True)
class Pattern:
    background: bytes | None
    hour24: bool
    elements: tuple[Element, ...]

    @property
    def kind(self) -> str:
        """music when something in it follows the sound, otherwise clock."""
        return "music" if any(element.type == "bars" for element in self.elements) else "clock"


# --- Reading ---------------------------------------------------------------------------------------


def _number(data: dict[str, Any], key: str, low: int, high: int) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{key} must be a whole number between {low} and {high}")
    return value


def _choice(data: dict[str, Any], key: str, options: Sequence[str]) -> str:
    value = data.get(key)
    if value not in options:
        raise ValueError(f"{key} must be one of {', '.join(options)}")
    return value


def _colour(data: dict[str, Any], key: str) -> Colour:
    value = data.get(key)
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError(f"{key} must look like #ff8800")
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _element(data: Any) -> Element:
    if not isinstance(data, dict):
        raise ValueError("Elements must be objects")
    kind = _choice(data, "type", (*TEXT_ELEMENTS, "progress", "bars"))
    place = {"type": kind, "x": _number(data, "x", -64, 64), "y": _number(data, "y", -64, 64)}
    place["colour"] = _colour(data, "colour")
    if kind in TEXT_ELEMENTS:
        text = data.get("text", "")
        if not isinstance(text, str) or len(text) > 40:
            raise ValueError("Text in a pattern is limited to 40 characters")
        if not pixelfont.supported(text.upper()):
            raise ValueError("Text in a pattern can only contain A to Z, digits, spaces and : . / - % °")
        return Element(**place, font=_choice(data, "font", tuple(pixelfont.FONTS)), text=text.upper())
    size = {"width": _number(data, "width", 1, 64), "height": _number(data, "height", 1, 64)}
    if kind == "progress":
        return Element(**place, **size)
    return Element(
        **place,
        **size,
        colour2=_colour(data, "colour2"),
        direction=_choice(data, "direction", DIRECTIONS),
        count=_number(data, "count", 1, MAX_BARS),
    )


def parse(data: Any) -> Pattern:
    """Check a pattern from the interface or the settings file; raises ValueError with an explanation."""
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        raise ValueError("This is not a pattern")
    if len(data["elements"]) > MAX_ELEMENTS:
        raise ValueError(f"A pattern can have {MAX_ELEMENTS} elements at most")
    background = data.get("background")
    if background is not None:
        try:
            background = base64.b64decode(background, validate=True)
        except (TypeError, binascii.Error) as error:
            raise ValueError("The background is not valid base64") from error
        if len(background) > 64 * 64 * 3:
            raise ValueError("The background is too large")
    if not isinstance(data.get("hour24"), bool):
        raise ValueError("hour24 must be true or false")
    return Pattern(background, data["hour24"], tuple(_element(each) for each in data["elements"]))


# --- Drawing ---------------------------------------------------------------------------------------


def render(
    pattern: Pattern, size: tuple[int, int], now: datetime, bands: Sequence[float] = (), level: float = 0
) -> tuple[Image.Image, list[Box]]:
    """Draw a pattern. Also returns the area of each element as x, y, width, height."""
    if pattern.background is None:
        image = Image.new("RGB", size)
    elif len(pattern.background) == size[0] * size[1] * 3:
        image = Image.frombytes("RGB", size, pattern.background)
    else:
        raise ValueError("The background was made for a display of another size")
    pen = ImageDraw.Draw(image)
    boxes = []
    for element in pattern.elements:
        if element.type == "bars":
            _draw_bars(pen, element, [level] if element.count == 1 else _resample(bands, element.count))
            boxes.append((element.x, element.y, element.width, element.height))
        elif element.type == "progress":
            _draw_progress(pen, element, now)
            boxes.append((element.x, element.y, element.width, element.height))
        else:
            width, height, squares = pixelfont.layout(_text(element, pattern, now), element.font)
            for x, y, edge in squares:
                left, top = element.x + x, element.y + y
                pen.rectangle((left, top, left + edge - 1, top + edge - 1), fill=element.colour)
            boxes.append((element.x, element.y, width, height))
    return image, boxes


def _text(element: Element, pattern: Pattern, now: datetime) -> str:
    # A leading zero would look odd on a 12-hour clock.
    hours = f"{now.hour:02d}" if pattern.hour24 else str(now.hour % 12 or 12)
    match element.type:
        case "time":
            return f"{hours}:{now.minute:02d}"
        case "hours":
            return hours
        case "minutes":
            return f"{now.minute:02d}"
        case "seconds":
            return f"{now.second:02d}"
        case "date":
            return next(
                line for line in format_date(now, date_pattern()).split("\n") if line != str(now.year)
            )
        case "year":
            return str(now.year)
        case "weekday":
            return weekday(now)
        case _:
            return element.text


def _draw_progress(pen: ImageDraw.ImageDraw, element: Element, now: datetime) -> None:
    """The seconds of the current minute as a growing line, along the longer side."""
    share = (now.second + 1) / 60
    if element.width >= element.height:
        right, bottom = element.x + math.ceil(element.width * share) - 1, element.y + element.height - 1
        pen.rectangle((element.x, element.y, right, bottom), fill=element.colour)
    else:
        top = element.y + element.height - math.ceil(element.height * share)
        right, bottom = element.x + element.width - 1, element.y + element.height - 1
        pen.rectangle((element.x, top, right, bottom), fill=element.colour)


def _resample(bands: Sequence[float], count: int) -> list[float]:
    """Spread the measured frequencies over any number of bars, keeping the loudest of each group."""
    if not bands:
        return [0.0] * count
    result = []
    for index in range(count):
        start = index * len(bands) // count
        result.append(max(bands[start : max(start + 1, (index + 1) * len(bands) // count)]))
    return result


def _draw_bars(pen: ImageDraw.ImageDraw, element: Element, values: Sequence[float]) -> None:
    sideways = element.direction in ("left", "right")
    across, along = (element.height, element.width) if sideways else (element.width, element.height)
    for index, value in enumerate(values):
        first = index * across // len(values)
        last = (index + 1) * across // len(values) - 1
        if last - first >= 1 and len(values) > 1:
            last -= 1  # A gap between bars, where there is room for one.
        if last < first:
            continue
        length = round(min(1.0, max(0.0, value)) * along)
        start = (along - length) // 2 if element.direction == "centre" else 0
        for step in range(start, start + length):
            # The second colour marks the loud end, which for centred bars is on both sides.
            if element.direction == "centre":
                share = abs(2 * step + 1 - along) / along
            else:
                share = step / max(1, along - 1)
            pair = zip(element.colour, element.colour2, strict=True)
            colour = tuple(round(low + (high - low) * share) for low, high in pair)
            position = along - 1 - step if element.direction in ("up", "left") else step
            if sideways:
                x = element.x + position
                pen.line((x, element.y + first, x, element.y + last), fill=colour)
            else:
                y = element.y + position
                pen.line((element.x + first, y, element.x + last, y), fill=colour)
