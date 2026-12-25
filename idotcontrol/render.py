"""Turn pictures, animations and text into exact full-screen pixels."""

from __future__ import annotations

import io
import struct
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageCms, ImageColor, ImageDraw, ImageEnhance, ImageFont, ImageOps, ImageSequence

Size = tuple[int, int]
Colour = tuple[int, int, int]

FITS = ("cover", "contain", "stretch")
MAX_FRAMES = 500
MAX_TEXT = 200
MIN_FONT_SIZE = 8
"""Smaller letters turn into unreadable specks on LEDs."""
DEFAULT_FONT = "Default"


@dataclass(frozen=True)
class Frame:
    image: Image.Image
    duration_ms: int


# --- Pictures --------------------------------------------------------------------------------------


def _to_srgb(image: Image.Image) -> Image.Image:
    """Apply an embedded colour profile. Without this, screenshots of a Mac lose much of their colour."""
    rgba = image.convert("RGBA")
    profile = image.info.get("icc_profile")
    if not profile:
        return rgba
    source = image if image.mode in ("CMYK", "L") else rgba.convert("RGB")
    try:
        colours = ImageCms.profileToProfile(
            source,
            ImageCms.ImageCmsProfile(io.BytesIO(profile)),
            ImageCms.createProfile("sRGB"),
            outputMode="RGB",
        )
    except (ImageCms.PyCMSError, OSError):
        return rgba  # A damaged or unsuitable profile is no reason to refuse the picture.
    colours.putalpha(rgba.getchannel("A"))
    return colours


@dataclass(frozen=True)
class Correction:
    """What makes the LEDs look like a monitor. Applied to everything just before it is sent.

    Contrast from 0 to 100 darkens the middle tones: monitors show a middle grey with about a fifth of the
    full light, while LEDs that follow the value directly give half of it, which looks washed out. Colour from
    0 to 100 adds up to double the saturation. Red, green and blue are the share of each kind of LED in
    percent, because their mixture is hardly ever a neutral white.
    """

    contrast: int = 0
    colour: int = 0
    red: int = 100
    green: int = 100
    blue: int = 100

    def apply(self, image: Image.Image) -> Image.Image:
        image = image.convert("RGB")
        if self.colour:
            image = ImageEnhance.Color(image).enhance(1 + self.colour / 100)
        exponent = 1 + 1.5 * self.contrast / 100
        curve = [(value / 255) ** exponent * 255 for value in range(256)]
        shares = (self.red, self.green, self.blue)
        return image.point([round(value * share / 100) for share in shares for value in curve])

    def apply_colour(self, colour: Colour) -> Colour:
        return self.apply(Image.new("RGB", (1, 1), colour)).getpixel((0, 0))


def test_picture(size: Size) -> Image.Image:
    """Colours and greys to compare the display with the monitor."""
    rows = (
        ("#ff0000", "#00ff00", "#0000ff", "#ffffff"),
        ("#ffff00", "#00ffff", "#ff00ff", "#ff8000"),
        ("#e0a080", "#806040", "#80b0e0", "#608040"),
        ("#404040", "#808080", "#b0b0b0", "#ffffff"),
    )
    small = Image.new("RGB", (4, 4))
    for y, row in enumerate(rows):
        for x, colour in enumerate(row):
            small.putpixel((x, y), ImageColor.getrgb(colour))
    return small.resize(size, Image.Resampling.NEAREST)


def fit_image(image: Image.Image, size: Size, fit: str = "cover", pixel_art: bool = False) -> Image.Image:
    """Scale an image to exactly size: fill and crop, letterbox, or stretch."""
    if fit not in FITS:
        raise ValueError(f"fit must be one of {', '.join(FITS)}")
    method = Image.Resampling.NEAREST if pixel_art else Image.Resampling.LANCZOS
    rgba = _to_srgb(image)
    if fit == "cover":
        scaled = ImageOps.fit(rgba, size, method)
    elif fit == "contain":
        scaled = ImageOps.pad(rgba, size, method, color=(0, 0, 0, 0))
    else:
        scaled = rgba.resize(size, method)
    canvas = Image.new("RGBA", size, (0, 0, 0, 255))
    canvas.alpha_composite(scaled)
    return canvas.convert("RGB")


def load_media(data: bytes, size: Size, fit: str, pixel_art: bool) -> list[Frame]:
    """Decode an uploaded picture or animation into full-screen frames."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            count = getattr(source, "n_frames", 1)
            if count > MAX_FRAMES:
                raise ValueError(f"The animation has {count} frames, the limit is {MAX_FRAMES}")
            if count == 1:
                return [Frame(fit_image(ImageOps.exif_transpose(source), size, fit, pixel_art), 0)]
            return [
                Frame(fit_image(frame, size, fit, pixel_art), int(frame.info.get("duration") or 100))
                for frame in ImageSequence.Iterator(source)
            ]
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(f"This file cannot be read as an image: {error}") from error


# --- GIF encoding ----------------------------------------------------------------------------------
#
# The firmware garbles GIFs whose frames have colour tables of different sizes or cover only part of
# the screen, which is what general-purpose encoders produce. This encoder always writes complete
# frames and 256-entry tables.


def encode_gif(frames: Sequence[Frame]) -> bytes:
    """Encode frames of equal size as an endlessly looping GIF."""
    if not frames:
        raise ValueError("An animation needs at least one frame")
    width, height = frames[0].image.size
    merged: list[Frame] = []
    for frame in frames:
        if merged and merged[-1].image.tobytes() == frame.image.tobytes():
            merged[-1] = Frame(frame.image, merged[-1].duration_ms + frame.duration_ms)
        else:
            merged.append(frame)

    indexed, shared_table = _index_frames([frame.image for frame in merged])
    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", width, height, 0xF7 if shared_table else 0x70, 0, 0)
    out += shared_table or b""
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    for frame, (pixels, table) in zip(merged, indexed, strict=True):
        hundredths = min(0xFFFF, max(2, round(frame.duration_ms / 10)))
        out += b"\x21\xf9\x04" + struct.pack("<BHBB", 0x08, hundredths, 0, 0)
        out += b"\x2c" + struct.pack("<HHHHB", 0, 0, width, height, 0x87 if table else 0)
        out += table or b""
        out += b"\x08"
        packed = _lzw(pixels)
        for offset in range(0, len(packed), 255):
            block = packed[offset : offset + 255]
            out += bytes((len(block),)) + block
        out += b"\x00"
    return bytes(out + b"\x3b")


def _index_frames(images: Sequence[Image.Image]) -> tuple[list[tuple[bytes, bytes | None]], bytes | None]:
    """Map pixels to palette indices, with one shared table if all colours fit into it."""
    colours: dict[bytes, int] = {}
    result: list[tuple[bytes, bytes | None]] = []
    for image in images:
        raw = image.tobytes()
        pixels = bytearray()
        for offset in range(0, len(raw), 3):
            index = colours.setdefault(raw[offset : offset + 3], len(colours))
            if index > 255:
                return [_quantise(each) for each in images], None
            pixels.append(index)
        result.append((bytes(pixels), None))
    return result, b"".join(colours).ljust(768, b"\x00")


def _quantise(image: Image.Image) -> tuple[bytes, bytes]:
    reduced = image.quantize(256, dither=Image.Dither.NONE)
    return reduced.tobytes(), bytes(reduced.getpalette("RGB") or ())[:768].ljust(768, b"\x00")


def _lzw(pixels: bytes) -> bytes:
    """GIF flavour of LZW with 8-bit symbols."""
    clear, end = 256, 257
    out = bytearray()
    buffer = bits = 0
    width = 9
    table: dict[tuple[int, int], int] = {}
    next_code = 258

    def emit(code: int) -> None:
        nonlocal buffer, bits
        buffer |= code << bits
        bits += width
        while bits >= 8:
            out.append(buffer & 0xFF)
            buffer >>= 8
            bits -= 8

    emit(clear)
    prefix = pixels[0]
    for symbol in pixels[1:]:
        known = table.get((prefix, symbol))
        if known is not None:
            prefix = known
            continue
        emit(prefix)
        if next_code < 4096:
            table[(prefix, symbol)] = next_code
            if next_code == 1 << width:
                width += 1
            next_code += 1
        else:
            emit(clear)
            table.clear()
            next_code, width = 258, 9
        prefix = symbol
    emit(prefix)
    # The decoder adds one more entry after reading the last pixel code, which can widen the end code.
    if next_code == 1 << width and width < 12:
        width += 1
    emit(end)
    if bits:
        out.append(buffer & 0xFF)
    return bytes(out)


# --- Text ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def fonts() -> dict[str, Path]:
    """Fonts installed on this computer by display name."""
    home = Path.home()
    if sys.platform == "darwin":
        roots = [Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library/Fonts"]
    else:
        roots = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            home / ".local/share/fonts",
            home / ".fonts",
        ]
    found = {
        path.stem: path
        for root in roots
        if root.is_dir()
        for path in root.rglob("*")
        if path.suffix.lower() in {".ttf", ".otf", ".ttc"} and not path.name.startswith(".")
    }
    return dict(sorted(found.items(), key=lambda item: item[0].lower()))


def load_font(name: str, pixels: int) -> ImageFont.FreeTypeFont:
    """Load an installed font by name. Paths are deliberately not accepted."""
    if name == DEFAULT_FONT:
        font = ImageFont.load_default(pixels)
        if not isinstance(font, ImageFont.FreeTypeFont):
            raise ValueError("This Pillow installation has no FreeType support")
        return font
    path = fonts().get(name)
    if path is None:
        raise ValueError(f"Font {name!r} is not installed")
    try:
        return ImageFont.truetype(str(path), pixels)
    except OSError as error:
        raise ValueError(f"Font {name!r} cannot be used: {error}") from error


def _clean(text: str) -> str:
    text = text.strip()
    if not text:
        raise ValueError("Please enter some text")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Text is limited to {MAX_TEXT} characters")
    return text


def _mask(text: str, font: ImageFont.FreeTypeFont) -> Image.Image:
    """Draw text without anti-aliasing, cropped to its visible pixels."""
    probe = ImageDraw.Draw(Image.new("1", (1, 1)))
    left, top, right, bottom = probe.multiline_textbbox((0, 0), text, font=font, spacing=1, align="center")
    size = (max(1, int(right - left) + 4), max(1, int(bottom - top) + 4))
    mask = Image.new("1", size)
    ImageDraw.Draw(mask).multiline_text(
        (2 - left, 2 - top), text, fill=1, font=font, spacing=1, align="center"
    )
    box = mask.getbbox()
    if box is None:
        raise ValueError("This font has no visible characters for the text")
    return mask.crop(box)


def _wraps(text: str) -> list[str]:
    """All greedy word wraps of text, from one word per line to a single line."""
    words = text.split()
    result = {text}
    for limit in range(max(map(len, words)), len(text) + 1):
        lines = [words[0]]
        for word in words[1:]:
            if len(lines[-1]) + 1 + len(word) <= limit:
                lines[-1] += " " + word
            else:
                lines.append(word)
        result.add("\n".join(lines))
    return sorted(result)


def text_static(text: str, size: Size, font: str, colour: Colour, background: Colour) -> Image.Image:
    """Wrap text and choose the largest font size at which it fills the screen without clipping."""
    best: Image.Image | None = None
    pixels = MIN_FONT_SIZE
    for candidate in _wraps(_clean(text)):
        # A wrap only matters if it fits at a larger size than the best one so far.
        while pixels <= size[1] * 2:
            mask = _mask(candidate, load_font(font, pixels))
            if mask.width > size[0] or mask.height > size[1]:
                break
            best = mask
            pixels += 1
    if best is None:
        raise ValueError("Too much text to be readable on one screen; use scrolling text instead")
    image = Image.new("RGB", size, background)
    image.paste(colour, ((size[0] - best.width) // 2, (size[1] - best.height) // 2), best)
    return image


def text_lines(text: str, size: Size, colour: Colour) -> Image.Image:
    """Fill the screen with given lines, each as large as it can be."""
    lines = text.splitlines()
    image = Image.new("RGB", size)
    room = size[1] // len(lines)
    for number, line in enumerate(lines):
        mask = text_static(line, (size[0], room - 2), DEFAULT_FONT, (255, 255, 255), (0, 0, 0)).convert("1")
        image.paste(colour, (0, number * room + 1), mask)
    return image


def text_scroll(
    text: str, size: Size, font: str, colour: Colour, background: Colour, height: int, speed: int
) -> list[Frame]:
    """Scroll text from right to left. Height is in pixels, speed in pixels per second."""
    text = " ".join(_clean(text).split())
    if not 5 <= height <= size[1]:
        raise ValueError(f"Text height must be between 5 and {size[1]} pixels")
    if not 5 <= speed <= 100:
        raise ValueError("Scroll speed must be between 5 and 100 pixels per second")
    # Grow the font until its visible pixels, not its nominal size, reach the requested height.
    mask = _mask(text, load_font(font, 5))
    for pixels in range(6, height * 3):
        larger = _mask(text, load_font(font, pixels))
        if larger.height > height:
            break
        mask = larger
    distance = mask.width + size[0]
    step = max(1, -(-distance // MAX_FRAMES), round(speed / 30))
    duration = max(20, round(1000 * step / speed))
    top = (size[1] - mask.height) // 2
    frames = []
    for offset in range(0, distance, step):
        image = Image.new("RGB", size, background)
        image.paste(colour, (size[0] - offset, top), mask)
        frames.append(Frame(image, duration))
    return frames


def text_cells(text: str, font: str, large: bool) -> list[bytes]:
    """Bitmaps for the built-in text mode: 16x32 pixels per character, or 8x16."""
    width, height = (16, 32) if large else (8, 16)
    text = " ".join(_clean(text).split())
    for pixels in range(height * 2, 4, -1):
        loaded = load_font(font, pixels)
        ascent, descent = loaded.getmetrics()
        boxes = [loaded.getbbox(char, mode="1") for char in text]
        if ascent + descent <= height * 1.25 and max(box[2] - box[0] for box in boxes) <= width:
            break
    cells = []
    for char, box in zip(text, boxes, strict=True):
        cell = Image.new("1", (width, height))
        x = (width - (box[2] - box[0])) // 2 - box[0]
        ImageDraw.Draw(cell).text((x, (height - ascent - descent) // 2), char, fill=1, font=loaded)
        # Pillow packs the leftmost pixel into the highest bit, the display expects it in the lowest.
        cells.append(bytes(int(f"{byte:08b}"[::-1], 2) for byte in cell.tobytes()))
    return cells
