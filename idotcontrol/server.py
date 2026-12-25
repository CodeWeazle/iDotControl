"""Local web server: serves the interface and turns its requests into display operations."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import ipaddress
import logging
import math
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import web
from PIL import Image

from . import mcp, messages, patterns, protocol, render
from .display import Display, DisplayError
from .gallery import Gallery
from .link import LinkError
from .monitor import STANDARD, Monitor, Slideshow
from .render import Frame
from .system import Settings, date_pattern, format_date

log = logging.getLogger(__name__)

WEB = Path(__file__).parent / "web"
MAX_UPLOAD = 20 * 1024 * 1024
MAX_PATTERNS = 50
LOCAL_HOSTS = {"127.0.0.1", "localhost"}

# Preferences that describe the display, with the values used until the user changes them.
CORRECTION = {
    "contrast": ("picture-contrast", 60),
    "colour": ("picture-colour", 20),
    "red": ("led-red", 100),
    "green": ("led-green", 100),
    "blue": ("led-blue", 100),
}

Body = dict[str, Any]
Painter = Callable[[], Awaitable[tuple[Image.Image, float]]]
"""Draws the current picture and says after how many seconds to ask again."""


# These actions do not replace the picture, so a running clock continues.
KEEPS_CLOCK = {"scan", "brightness", "power", "rotate", "freeze", "time", "eco", "preferences"}
KEEPS_CLOCK |= {"pattern-save", "pattern-delete", "pattern-preview", "saved-delete", "message"}

# Steps of a continuous flow. They wait while a message is shown, instead of ending it.
STREAMED = {"draw", "music-level", "music-bands", "pattern-sound"}

# These continue after a restart.
RESUMED = {"clock", "pattern-show", "system"}

# Whoever sends a continuous flow waits for each answer, so this sets the pace while a message is shown.
HOLD_SECONDS = 0.05

# The rhythm of the display's own date function.
CLOCK_SECONDS = 30.0
DATE_SECONDS = 5.0


@dataclass(eq=False)
class ClockCycle:
    """A clock that this program keeps up to date: either with the date from time to time, or a whole pattern.

    It is ended with an event instead of cancelling the task: cancelling could cut a Bluetooth packet in half.
    """

    restart: Callable[[ClockCycle], None]
    """Begins an equal cycle again, after something that should have replaced it has failed."""
    farewell: bytes | None = None
    """Command that leaves a correct clock behind when the program ends, None if one is shown already."""
    begin: Callable[[], Awaitable[None]] | None = None
    """Shows what the cycle expects to find on the display when it starts, None if it draws at once."""
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None

    async def stopped_within(self, seconds: float) -> bool:
        try:
            await asyncio.wait_for(self.stop.wait(), seconds)
        except TimeoutError:
            return False
        return True


class Controller:
    """Everything the interface can do. Each public action is one entry in self.actions."""

    def __init__(self, display: Display, settings: Path | None = None) -> None:
        self.display = display
        self.settings = Settings(settings)
        self.gallery = Gallery(self.settings)
        self._repeat: Callable[[], Awaitable[None]] | None = None
        """Sends the current picture again, None if the display draws by itself."""
        self._restore: Callable[[], Awaitable[None]] | None = None
        """Brings back what is shown now after a message, None if that is not possible."""
        self._countdown = messages.Countdown()
        self.messages = messages.Messages(self._show_message, self._take_over)
        self.display.correction = self._correction()
        self.monitor = Monitor()
        self.revision = 0
        """Grows with every change of the preferences, so that other open pages notice it."""
        self._clock: ClockCycle | None = None
        self.showing = "Unknown"
        self.preview: bytes | None = None
        """Last picture sent, as raw RGB; None when the display draws its own content."""
        self.actions: dict[str, Callable[[Body], Awaitable[Any]]] = {
            "scan": self.scan,
            "connect": self.connect,
            "disconnect": self.disconnect,
            "brightness": lambda b: self._setting(protocol.brightness(_int(b, "value"))),
            "power": lambda b: self._setting(protocol.screen_power(_bool(b, "on"))),
            "rotate": lambda b: self._setting(protocol.rotate(_bool(b, "on"))),
            "freeze": lambda b: self._setting(protocol.freeze()),
            "time": lambda b: self.display.set_time(),
            "eco": self.eco,
            "reset": self.reset,
            "clock": self.clock,
            "countdown": self.countdown,
            "stopwatch": self.stopwatch,
            "scoreboard": self.scoreboard,
            "colour": self.colour,
            "effect": self.effect,
            "music": self.music,
            "music-level": self.music_level,
            "music-bands": self.music_bands,
            "text": self.text,
            "draw": self.draw,
            "animation": self.animation,
            "delete-slots": self.delete_slots,
            "preferences": self.preferences,
            "pattern-save": self.pattern_save,
            "pattern-delete": self.pattern_delete,
            "pattern-preview": self.pattern_preview,
            "pattern-show": self.pattern_show,
            "pattern-sound": self.pattern_sound,
            "saved-delete": self.saved_delete,
            "system": self.system,
            "message": self.message,
            "test-picture": self.test_picture,
        }

    # --- Connection --------------------------------------------------------------------------------

    async def scan(self, body: Body) -> Any:
        return [vars(found) for found in await self.display.scan()]

    async def connect(self, body: Body) -> None:
        address = _str(body, "address")
        await self.display.connect(address)
        self._mode("Unknown")
        self.settings.set("address", address)

    async def disconnect(self, body: Body) -> None:
        await self.display.disconnect()

    async def resume(self) -> None:
        """Connect to the last used display, and continue what kept changing, such as the clock."""
        address = self.settings.values.get("address")
        if not address:
            return
        clock = self.settings.values.get("clock")
        try:
            await self.display.connect(address)
            if clock:
                # Earlier versions did not store the action.
                action = clock.get("action", "pattern-show" if "pattern" in clock else "clock")
                if action in RESUMED:
                    await self.run(action, clock)
        except (LinkError, DisplayError) as error:
            log.warning("Last used display is not available: %s", error)
        except ValueError as error:
            log.warning("Ignoring the stored clock: %s", error)

    async def close(self) -> None:
        """End everything in an orderly way, leaving a running clock behind rather than a standing picture."""
        await self.messages.end()
        cycle = self._stop_clock()
        try:
            if cycle:
                await cycle.task
                if cycle.farewell:
                    await self.display.send(cycle.farewell)
            await self.display.disconnect()
        except (LinkError, DisplayError) as error:
            log.warning("%s", error)

    # --- Dispatch ----------------------------------------------------------------------------------

    async def run(self, name: str, body: Body) -> Any:
        """Execute an action by name."""
        action = self.actions[name]
        if name in KEEPS_CLOCK:
            return await action(body)
        if name in STREAMED and self.messages.holding:
            self.messages.hold(lambda: self._exchange(lambda: action(body)))
            await asyncio.sleep(HOLD_SECONDS)
            return None
        return await self.replace(lambda: action(body), {"action": name} | body if name in RESUMED else None)

    async def replace(self, show: Callable[[], Awaitable[Any]], clock: Body | None = None) -> Any:
        """Show something else, also instead of a message."""
        async with self.messages.turn:
            result = await self._exchange(show, clock)
            self.messages.dismiss()
        return result

    async def _exchange(self, show: Callable[[], Awaitable[Any]], clock: Body | None = None) -> Any:
        """The clock stops first, so that no date can overwrite the new picture."""
        cycle = self._stop_clock()
        self._repeat = None  # A changed colour setting must not bring the old picture back.
        try:
            result = await show()
        except Exception:
            if cycle and self._clock is None:
                cycle.restart(cycle)
            raise
        self.settings.set("clock", clock)
        return result

    # --- Preferences -------------------------------------------------------------------------------

    def _correction(self) -> render.Correction:
        """The colour settings of the display. Unusable values count as not set."""
        stored = self.settings.values.get("preferences", {})
        values = {}
        for name, (key, default) in CORRECTION.items():
            text = str(stored.get(key, default))
            values[name] = int(text) if re.fullmatch(r"100|[0-9]{1,2}", text) else default
        return render.Correction(**values)

    async def _correct_colours(self) -> None:
        """Use changed colour settings at once for what is being shown."""
        correction = self._correction()
        if correction == self.display.correction:
            return
        self.display.correction = correction
        async with self.messages.turn:  # Otherwise a message could come back after its time.
            if self._repeat and self.display.connected:
                try:
                    await self._repeat()
                except (LinkError, DisplayError) as error:
                    log.warning("The changed colours could not be shown: %s", error)

    async def preferences(self, body: Body) -> None:
        """Merge the choices made in the interface into the stored ones; None removes a choice."""
        changes = _get(body, "values")
        if not isinstance(changes, dict):
            raise ValueError("values must be an object")
        stored = dict(self.settings.values.get("preferences", {}))
        for key, value in changes.items():
            if not re.fullmatch(r"[a-z0-9-]{1,40}", key):
                raise ValueError("Unknown kind of preference")
            if value is None:
                stored.pop(key, None)
            elif isinstance(value, (str, bool)) and len(str(value)) <= 1000:
                stored[key] = value
            else:
                raise ValueError("Preferences must be short texts or true or false")
        if len(stored) > 200:
            raise ValueError("Too many preferences")
        self.settings.set("preferences", stored)
        self.revision += 1
        await self._correct_colours()

    def state(self) -> Body:
        info = self.display.info
        return {
            "connected": self.display.connected,
            "name": self.display.name,
            "firmware": info.firmware if info else None,
            "protected": info.protected if info else None,
            "size": self.display.size,
            "progress": self.display.progress,
            "showing": self.showing,
            "revision": self.revision,
            "preview": base64.b64encode(self.preview).decode() if self.preview else None,
        }

    # --- Messages ----------------------------------------------------------------------------------

    @property
    def assistants_allowed(self) -> bool:
        """Whether AI assistants with the key get access; they do until it is switched off."""
        return self.settings.values.get("preferences", {}).get("mcp-on") is not False

    def _message_colour(self) -> protocol.Colour:
        """The colour chosen for messages; an unusable one counts as not set."""
        stored = self.settings.values.get("preferences", {})
        with contextlib.suppress(ValueError):
            return _parse_colour(stored.get("message-colour"))
        return _parse_colour(messages.DEFAULT_COLOUR)

    async def message(self, body: Body) -> Body:
        """Show a text for a short time, then continue with what was shown before."""
        colour = _colour(body, "colour") if "colour" in body else self._message_colour()
        seconds = _int({"seconds": messages.DEFAULT_SECONDS} | body, "seconds")
        frames, length = await asyncio.to_thread(
            messages.compose, _str(body, "text"), seconds, colour, self.display.size
        )
        if self.display.address is None:
            raise LinkError("No display is connected")
        return {"shown": await self.messages.add(messages.Message(frames, length)), "seconds": round(length)}

    async def _show_message(self, message: messages.Message) -> None:
        async def show() -> None:
            if self.display.drawing and len(message.frames) == 1:
                # Leaving the drawing mode can show the built-in clock for a moment.
                await self.display.draw(message.frames[0].image)
            else:
                await self.display.show_frames(message.frames)

        await show()
        self._mode("Message", message.frames[len(message.frames) // 2].image, show)

    async def _take_over(self) -> Callable[[], Awaitable[None]]:
        """Stop what is being shown for a message, and return the way back to it."""
        cycle = self._stop_clock()
        if cycle:
            await cycle.task
            return partial(self._restart, cycle)
        before = (self.showing, self.preview, self._repeat, self._restore)

        async def go_back() -> None:
            self.showing, self.preview, self._repeat, self._restore = before
            try:
                if self._restore:
                    await self._restore()
                else:
                    # Unknown content, such as from the phone app. A clock is better than an old message.
                    await self.display.set_time()
                    await self._show(protocol.clock(0, False, True, (255, 255, 255)), "Clock")
            except (LinkError, DisplayError) as error:
                log.warning("What was shown before the message could not be shown again: %s", error)

        return go_back

    async def _restart(self, cycle: ClockCycle) -> None:
        if cycle.begin:
            try:
                await cycle.begin()
                cycle.farewell = None
            except (LinkError, DisplayError) as error:
                log.warning("The clock could not be shown again after a message: %s", error)
        cycle.restart(cycle)

    # --- Settings and built-in modes ---------------------------------------------------------------

    async def _setting(self, data: bytes) -> None:
        await self.display.send(data)

    async def _show(self, data: bytes, label: str) -> None:
        await self.display.send(data)
        self._mode(label, restore=partial(self.display.send, data))

    def _mode(
        self,
        label: str,
        preview: Image.Image | None = None,
        repeat: Callable[[], Awaitable[None]] | None = None,
        restore: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.showing = label
        self.preview = preview.convert("RGB").tobytes() if preview else None
        # Most pictures are drawn live; everything else says how it is sent.
        self._repeat = repeat or (partial(self.display.draw, preview) if preview else None)
        self._restore = restore or self._repeat

    async def eco(self, body: Body) -> None:
        await self._setting(
            protocol.eco(_bool(body, "on"), _clock(body, "start"), _clock(body, "end"), _int(body, "level"))
        )

    async def reset(self, body: Body) -> None:
        await self._setting(protocol.reset())
        self._mode("Restarting")

    async def clock(self, body: Body) -> None:
        with_date, colour = _bool(body, "date"), _colour(body, "colour")
        # The display would show the date in a fixed format, so the date is not left to it.
        shown = self.display.correction.apply_colour(colour)
        command = protocol.clock(_int(body, "style"), False, _bool(body, "hour24"), shown)
        # The clock is only right if the time is, so set it every time.
        await self.display.set_time()
        await self._show(command, "Clock")
        if with_date:
            self._start_dates(command, colour)

    def _start_dates(self, command: bytes, colour: protocol.Colour, farewell: bytes | None = None) -> None:
        cycle = ClockCycle(
            lambda old: self._start_dates(command, colour, old.farewell),
            farewell,
            partial(self._show, command, "Clock"),
        )
        cycle.task = asyncio.create_task(self._show_dates(cycle, command, colour))
        self._clock = cycle

    def _stop_clock(self) -> ClockCycle | None:
        cycle, self._clock = self._clock, None
        if cycle:
            cycle.stop.set()
        return cycle

    async def _show_dates(self, cycle: ClockCycle, command: bytes, colour: protocol.Colour) -> None:
        """Alternate between the display's clock and a date in the format of the system settings."""
        while not await cycle.stopped_within(DATE_SECONDS if cycle.farewell else CLOCK_SECONDS):
            try:
                if cycle.farewell:
                    self._repeat = None
                    await self.display.send(command)
                    image = None
                else:
                    text = format_date(date.today(), date_pattern())
                    image = await asyncio.to_thread(render.text_lines, text, self.display.size, colour)
                    await self.display.draw(image)
            except (LinkError, DisplayError) as error:
                log.warning("The date could not be shown: %s", error)
                continue
            cycle.farewell = command if image else None
            if not cycle.stop.is_set():
                self._mode("Clock", image)

    # --- Patterns ----------------------------------------------------------------------------------

    @property
    def patterns(self) -> dict[str, Any]:
        return self.settings.values.get("patterns", {})

    def _pattern(self, body: Body) -> tuple[str, patterns.Pattern]:
        name = _str(body, "pattern")
        if name not in self.patterns:
            raise ValueError(f"There is no pattern called {name}")
        return name, patterns.parse(self.patterns[name])

    async def pattern_save(self, body: Body) -> None:
        name = _str(body, "name").strip()
        if not 1 <= len(name) <= 30:
            raise ValueError("Please give the pattern a name of up to 30 characters")
        data = _get(body, "data")
        if not patterns.parse(data).elements:
            raise ValueError("Please add at least one element, such as the time or bars")
        if name not in self.patterns and len(self.patterns) >= MAX_PATTERNS:
            raise ValueError(f"No more than {MAX_PATTERNS} patterns can be stored")
        self.settings.set("patterns", self.patterns | {name: data})
        self.revision += 1

    async def pattern_delete(self, body: Body) -> None:
        name, _ = self._pattern(body)
        self.settings.set("patterns", {key: data for key, data in self.patterns.items() if key != name})
        self.revision += 1

    async def pattern_preview(self, body: Body) -> Body:
        """Draw a pattern that need not be saved, with made-up sound."""
        now = datetime.now()
        phase = now.timestamp() % 1000 * 3
        bands = [0.55 + 0.45 * math.sin(phase + index / 3) for index in range(32)]
        pattern = patterns.parse(_get(body, "data"))
        image, boxes = patterns.render(pattern, self.display.size, now, bands, 0.6 + 0.4 * math.sin(phase))
        return {"pixels": base64.b64encode(image.tobytes()).decode(), "boxes": boxes}

    async def pattern_show(self, body: Body) -> None:
        name, pattern = self._pattern(body)
        image, _ = patterns.render(pattern, self.display.size, datetime.now())
        await self.display.set_time()
        await self.display.draw(image)
        self._mode(f"Pattern {name}", image)
        self._start_pattern(name, pattern)

    def _start_pattern(self, name: str, pattern: patterns.Pattern) -> None:
        # Without this program the picture would stand still and show a wrong time.
        colour = self.display.correction.apply_colour(pattern.elements[0].colour)
        farewell = protocol.clock(0, False, pattern.hour24, colour)

        async def paint() -> tuple[Image.Image, float]:
            image, _ = patterns.render(pattern, self.display.size, datetime.now())
            # Wake up just after the next full second; most of the time nothing has changed then.
            return image, 1.01 - datetime.now().microsecond / 1_000_000

        self._start_live(f"Pattern {name}", paint, farewell)

    # --- Pictures that keep changing ---------------------------------------------------------------

    def _start_live(self, label: str, paint: Painter, farewell: bytes) -> None:
        cycle = ClockCycle(lambda old: self._start_live(label, paint, farewell), farewell)
        cycle.task = asyncio.create_task(self._show_live(cycle, label, paint))
        self._clock = cycle

    async def _show_live(self, cycle: ClockCycle, label: str, paint: Painter) -> None:
        shown = None
        pause = 0.0
        while not await cycle.stopped_within(pause):
            try:
                image, pause = await paint()
                if image.tobytes() == shown or cycle.stop.is_set():
                    continue
                await self.display.draw(image)
            except (LinkError, DisplayError, OSError) as error:  # OSError: a sensor or disk failed.
                log.warning("%s could not be shown: %s", label, error)
                pause = 5
                continue
            shown = image.tobytes()
            if not cycle.stop.is_set():
                self._mode(label, image)

    def _system_colours(self) -> dict[str, protocol.Colour]:
        """Colours chosen for the system values; unusable ones count as not set."""
        stored = self.settings.values.get("preferences", {})
        colours = dict(STANDARD)
        for name in colours:
            with contextlib.suppress(ValueError):
                colours[name] = _parse_colour(stored.get(f"system-colour-{name}"))
        return colours

    async def system(self, body: Body) -> None:
        """Values of this computer, page by page."""
        names = [each for each in _list(body, "metrics") if isinstance(each, str)]
        show = Slideshow(self.monitor, names, _int(body, "perPage"), _int(body, "seconds"), self.display.size)

        async def paint() -> tuple[Image.Image, float]:
            # Read every time, so that a changed colour shows without starting again.
            return await asyncio.to_thread(show.picture, self._system_colours())

        image, _ = await paint()
        await self.display.set_time()
        await self.display.draw(image)
        self._mode("System values", image)
        # Old values must not stay on the display when this program ends.
        self._start_live("System values", paint, protocol.clock(0, False, True, (255, 255, 255)))

    async def pattern_sound(self, body: Body) -> None:
        """One picture of a pattern with the sound that the interface has just heard."""
        name, pattern = self._pattern(body)
        bands = [_share(each) for each in _list(body, "bands")[: patterns.MAX_BARS]]
        level = _share(_get(body, "level"))
        image, _ = patterns.render(pattern, self.display.size, datetime.now(), bands, level)
        await self.display.draw(image)
        self._mode(f"Pattern {name}", image)

    async def countdown(self, body: Body) -> None:
        mode = _int(body, "mode")
        minutes, seconds = (_int(body, "minutes"), _int(body, "seconds")) if mode == 1 else (0, 0)
        if mode == 1 and not minutes and not seconds:
            raise ValueError("Please set a time first")
        await self.display.send(protocol.countdown(mode, minutes, seconds))
        self._countdown.change(mode, minutes * 60 + seconds)
        self._mode("Countdown", restore=self._continue_countdown)

    async def _continue_countdown(self) -> None:
        for command in self._countdown.commands():
            await self.display.send(command)

    async def stopwatch(self, body: Body) -> None:
        mode = _int(body, "mode")
        await self.display.send(protocol.stopwatch(mode))
        # Starting again would begin at zero, so a running stopwatch is resumed.
        again = protocol.stopwatch(3 if mode == 1 else mode)
        self._mode("Stopwatch", restore=partial(self.display.send, again))

    async def scoreboard(self, body: Body) -> None:
        await self._show(protocol.scoreboard(_int(body, "left"), _int(body, "right")), "Scoreboard")

    async def colour(self, body: Body) -> None:
        colour = _colour(body, "colour")

        async def fill() -> None:
            await self.display.send(protocol.solid_colour(self.display.correction.apply_colour(colour)))

        await fill()
        self._mode("Solid colour", Image.new("RGB", self.display.size, colour), fill)

    async def effect(self, body: Body) -> None:
        correct = self.display.correction.apply_colour
        colours = [correct(_parse_colour(each)) for each in _list(body, "colours")]
        await self._show(protocol.effect(_int(body, "style"), colours), "Colour effect")

    async def music(self, body: Body) -> None:
        await self._show(protocol.music(_int(body, "mode"), _int(body, "sensitivity")), "Music visualiser")

    async def music_level(self, body: Body) -> None:
        await self._sound(protocol.music_level(_int(body, "scene"), _int(body, "level")))

    async def music_bands(self, body: Body) -> None:
        bands = [_int({"band": each}, "band") for each in _list(body, "bands")]
        await self._sound(protocol.music_bands(_int(body, "scene"), bands))

    async def _sound(self, data: bytes) -> None:
        await self.display.stream(data)
        self._mode("Music from the computer's microphone", restore=partial(self.display.stream, data))

    # --- Pixels ------------------------------------------------------------------------------------

    async def _frames(self, frames: list[Frame], label: str, body: Body) -> None:
        slot = _int(body, "slot") if body.get("slot") not in (None, "") else None
        seconds = _int(body, "seconds") if slot is not None else 5
        await self.display.show_frames(frames, slot, seconds)
        if slot is None:
            self._mode(label, frames[len(frames) // 2].image, lambda: self.display.show_frames(frames))
        else:
            self._mode(f"Stored slideshow (slot {slot + 1} updated)")

    async def text(self, body: Body) -> None:
        text, font = _str(body, "text"), _str(body, "font")
        colour, background = _colour(body, "colour"), _colour(body, "background")
        kind, size = _str(body, "kind"), self.display.size
        if kind == "static":
            image = await asyncio.to_thread(render.text_static, text, size, font, colour, background)
            await self._frames([Frame(image, 0)], "Text", body)
        elif kind == "scroll":
            height, speed = _int(body, "height"), _int(body, "speed")
            frames = await asyncio.to_thread(
                render.text_scroll, text, size, font, colour, background, height, speed
            )
            await self._frames(frames, "Scrolling text", body)
        elif kind == "device":
            large = _bool(body, "large")
            cells = await asyncio.to_thread(render.text_cells, text, font, large)
            packet = protocol.text_packet(
                cells,
                large,
                _int(body, "effect"),
                _int(body, "speed"),
                _int(body, "colourMode"),
                self.display.correction.apply_colour(colour),
                self.display.correction.apply_colour(background) if any(background) else None,
            )
            await self.display.show_text(packet)
            self._mode("Built-in text", restore=partial(self.display.show_text, packet))
        else:
            raise ValueError("Unknown kind of text")

    async def media(self, data: bytes, body: Body) -> None:
        frames = await asyncio.to_thread(
            render.load_media, data, self.display.size, _str(body, "fit"), body.get("pixelArt") == "true"
        )
        await self._frames(frames, "Picture" if len(frames) == 1 else "Animation", body)

    async def test_picture(self, body: Body) -> None:
        image = render.test_picture(self.display.size)
        await self.display.draw(image)
        self._mode("Test picture", image)

    async def draw(self, body: Body) -> None:
        image = self._decode(body.get("pixels"))
        await self.display.draw(image)
        self._mode(_str(body, "label") if "label" in body else "Drawing", image)

    async def animation(self, body: Body) -> None:
        duration = _int(body, "duration")
        if not 20 <= duration <= 10_000:
            raise ValueError("Frame time must be between 20 and 10000 milliseconds")
        images = [self._decode(each) for each in _list(body, "frames")]
        if not 1 <= len(images) <= render.MAX_FRAMES:
            raise ValueError(f"An animation needs between 1 and {render.MAX_FRAMES} frames")
        await self._frames([Frame(image, duration) for image in images], "Own animation", body)

    def _decode(self, pixels: Any) -> Image.Image:
        width, height = self.display.size
        try:
            raw = base64.b64decode(pixels, validate=True)
        except (TypeError, binascii.Error) as error:
            raise ValueError("Pixels are not valid base64") from error
        if len(raw) != width * height * 3:
            raise ValueError(f"Expected {width}x{height} pixels")
        return Image.frombytes("RGB", (width, height), raw)

    async def save(self, data: bytes, body: Body) -> str:
        name, kind = _str(body, "name"), _str(body, "kind")
        saved = self.gallery.save(name, kind, data)
        self.revision += 1
        return saved

    async def saved_delete(self, body: Body) -> None:
        self.gallery.delete(_str(body, "id"))
        self.revision += 1

    async def delete_slots(self, body: Body) -> None:
        slots = [int(each) for each in _list(body, "slots")]
        if not slots:
            raise ValueError("Please choose at least one slot")
        await self._setting(protocol.delete_slots(slots))


# --- Request validation ----------------------------------------------------------------------------


def _get(body: Body, key: str) -> Any:
    if key not in body:
        raise ValueError(f"Missing value: {key}")
    return body[key]


def _int(body: Body, key: str) -> int:
    value = _get(body, key)
    if isinstance(value, bool):
        raise ValueError(f"{key} must be a whole number")
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{key} must be a whole number") from error


def _share(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValueError("Loudness must be a number between 0 and 1")
    return float(value)


def _bool(body: Body, key: str) -> bool:
    value = _get(body, key)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    return value


def _str(body: Body, key: str) -> str:
    value = _get(body, key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be text")
    return value


def _list(body: Body, key: str) -> list[Any]:
    value = _get(body, key)
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list")
    return value


def _parse_colour(value: Any) -> protocol.Colour:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Colours must look like #ff8800")
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _colour(body: Body, key: str) -> protocol.Colour:
    return _parse_colour(_get(body, key))


def _clock(body: Body, key: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{2}):(\d{2})", _str(body, key))
    if not match:
        raise ValueError(f"{key} must be a time such as 22:30")
    return int(match[1]), int(match[2])


# --- HTTP ------------------------------------------------------------------------------------------


def _is_private(address: str | None) -> bool:
    """Whether an address belongs to this computer or a home network, as opposed to the internet."""
    try:
        return ipaddress.ip_address(address or "").is_private
    except ValueError:
        return False


def _is_allowed(request: web.Request) -> bool:
    """Whether the request comes from a permitted device and was addressed to this computer.

    The second part matters because a malicious web site can point its own name at a local address. Plain
    addresses and this computer's own name cannot be abused like that. Neither can its short name, alone or
    in a domain below .local, as some routers use it: such names do not exist on the internet.
    """
    host = urlsplit(f"//{request.host}").hostname or ""
    if host in LOCAL_HOSTS:
        return True
    if not request.app[LAN] or not _is_private(request.remote):
        return False
    own = socket.gethostname().lower()
    short = own.partition(".")[0]
    in_local_domain = host.startswith(f"{short}.") and host.endswith(".local")
    return _is_private(host) or host in {own, short} or in_local_domain


@web.middleware
async def guard(request: web.Request, handler: Callable) -> web.StreamResponse:
    """Refuse requests that other web sites make through the user's browser, and report errors as JSON."""
    origin = request.headers.get("Origin")
    if not _is_allowed(request) or (origin is not None and origin != f"http://{request.host}"):
        return web.json_response({"error": "This request is not allowed"}, status=403)
    try:
        return await handler(request)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    except (LinkError, DisplayError) as error:
        return web.json_response({"error": str(error)}, status=502)


CONTROLLER: web.AppKey[Controller] = web.AppKey("controller", Controller)
LAN: web.AppKey[bool] = web.AppKey("lan", bool)


async def _index(request: web.Request) -> web.StreamResponse:
    return web.FileResponse(WEB / "index.html")


async def _state(request: web.Request) -> web.StreamResponse:
    return web.json_response(request.app[CONTROLLER].state())


async def _preferences(request: web.Request) -> web.StreamResponse:
    controller = request.app[CONTROLLER]
    return web.json_response(
        {
            "values": controller.settings.values.get("preferences", {}),
            "patterns": controller.patterns,
            "saved": controller.gallery.entries,
            "revision": controller.revision,
        }
    )


async def _fonts(request: web.Request) -> web.StreamResponse:
    names = await asyncio.to_thread(render.fonts)
    return web.json_response([render.DEFAULT_FONT, *names])


async def _action(request: web.Request) -> web.StreamResponse:
    controller = request.app[CONTROLLER]
    name = request.match_info["name"]
    if name not in controller.actions:
        raise web.HTTPNotFound
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError("Expected a JSON object")
    return web.json_response({"result": await controller.run(name, body), "state": controller.state()})


async def _media(request: web.Request) -> web.StreamResponse:
    controller = request.app[CONTROLLER]
    data = await request.read()
    await controller.replace(lambda: controller.media(data, dict(request.query)))
    return web.json_response({"result": None, "state": controller.state()})


async def _system(request: web.Request) -> web.StreamResponse:
    values = await asyncio.to_thread(request.app[CONTROLLER].monitor.read)
    return web.json_response({"values": {name: each and each.text for name, each in values.items()}})


async def _save(request: web.Request) -> web.StreamResponse:
    controller = request.app[CONTROLLER]
    result = await controller.save(await request.read(), dict(request.query))
    return web.json_response({"result": result, "state": controller.state()})


# Contents never change under the same id.
KEEP = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}


async def _saved(request: web.Request) -> web.StreamResponse:
    data = await asyncio.to_thread(request.app[CONTROLLER].gallery.read, request.match_info["id"])
    # Never as a type the browser would open: an uploaded file must not run as part of this page.
    headers = KEEP | {"Content-Disposition": "attachment"}
    return web.Response(body=data, content_type="application/octet-stream", headers=headers)


async def _thumbnail(request: web.Request) -> web.StreamResponse:
    data = await asyncio.to_thread(request.app[CONTROLLER].gallery.thumbnail, request.match_info["id"])
    return web.Response(body=data, content_type="image/png", headers=KEEP)


async def _ask_for_newer(request: web.Request, response: web.StreamResponse) -> None:
    """After an update a browser would otherwise keep using its old copy of the interface for hours."""
    if request.path == "/" or request.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"  # Means: keep it, but ask whether it is still current.


def create_app(controller: Controller, lan: bool = False, mcp_key: str | None = None) -> web.Application:
    """Create the application. With lan, devices in the home network may use it as well.

    AI assistants get access at /mcp if there is a key for them.
    """
    app = web.Application(middlewares=[guard], client_max_size=MAX_UPLOAD)
    app[CONTROLLER] = controller
    app[LAN] = lan

    async def reconnect(app: web.Application):
        task = asyncio.create_task(controller.resume())
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await controller.close()

    app.cleanup_ctx.append(reconnect)
    app.on_response_prepare.append(_ask_for_newer)
    app.router.add_get("/", _index)
    app.router.add_get("/api/state", _state)
    app.router.add_get("/api/fonts", _fonts)
    app.router.add_get("/api/system", _system)
    app.router.add_get("/api/preferences", _preferences)
    app.router.add_post("/api/media", _media)
    app.router.add_post("/api/saved", _save)
    app.router.add_get("/api/saved/{id}", _saved)
    app.router.add_get("/api/saved/{id}/thumbnail", _thumbnail)
    app.router.add_post("/api/{name}", _action)
    if mcp_key:
        app.router.add_post("/mcp", mcp.handler(controller, mcp_key))
    app.router.add_static("/static", WEB)
    return app
