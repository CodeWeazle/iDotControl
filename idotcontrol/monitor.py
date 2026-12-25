"""Values of the computer this program runs on, such as load and temperatures, as pages for the display."""

from __future__ import annotations

import math
import os
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import psutil
from PIL import Image, ImageDraw

from . import pixelfont
from .smc import Smc

Colour = tuple[int, int, int]
Colours = dict[str, Colour]

GOOD, WARNING, CRITICAL, PLAIN, LABEL = "good", "warning", "critical", "plain", "label"
STANDARD: Colours = {
    LABEL: (150, 170, 200),
    GOOD: (0, 200, 80),
    WARNING: (255, 160, 0),
    CRITICAL: (255, 40, 20),
    PLAIN: (255, 255, 255),
}
"""Colours of the names, of values by how critical they are, and of values without a maximum."""
TRACK = (24, 28, 34)

REFRESH_SECONDS = 2.0
STALE_SECONDS = 10.0
PER_PAGE = {4: "small", 2: "medium", 1: "small"}
"""Values that fit on a page, and the size of their font. A single one is shown as a chart."""
HISTORY = 64

# The first sensor found counts: cores of Intel processors, of Apple processors, then next to the processor.
CPU_SENSORS = ("TCXC", "TC0E", "TC0F", "TC0D", "TC0C", "Tp09", "Tp01", "Tp05", "Tp0D", "Tf04", "Te05", "TC0P")
SINK_SENSORS = ("Th1H", "Th0H", "Th2H")
LINUX_CPU = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz")
LINUX_NETWORK = Path("/sys/class/net")


@dataclass(frozen=True)
class Reading:
    text: str
    share: float | None = None
    """Length of the bar from 0 to 1, None for values without a maximum."""
    level: str = PLAIN
    amount: float | None = None
    """The number itself where there is no share, so that charts can compare it."""


def _level(value: float, warning: float, critical: float) -> str:
    return CRITICAL if value >= critical else WARNING if value >= warning else GOOD


def _percent(value: float | None, amber: float = 75, red: float = 90) -> Reading | None:
    if value is None:
        return None
    return Reading(f"{round(value)}%", value / 100, _level(value, amber, red))


def _degrees(value: float | None, amber: float, red: float) -> Reading | None:
    if value is None:
        return None
    return Reading(f"{round(value)}°", value / 100, _level(value, amber, red))


def _rate(value: float | None) -> Reading | None:
    """Bytes per second in at most four characters."""
    if value is None:
        return None
    amount = value
    for unit in "KMG":
        value /= 1000
        if value < 9.95 and unit != "K":
            return Reading(f"{value:.1f}{unit}", amount=amount)
        if value < 999.5:
            return Reading(f"{round(value)}{unit}", amount=amount)
    return Reading("999G", amount=amount)


class Monitor:
    """Reads all values at once. Not available ones are None. Takes a moment, so call it from a thread."""

    def __init__(self, smc: Smc | None = None) -> None:
        self._smc = smc or Smc()
        self._lock = threading.Lock()
        self._network: tuple[int, int] | None = None
        self._processor = (0.0, 0.0)
        self._load: float | None = None
        self._taken = self._recorded = -math.inf
        self._history: dict[str, deque[Reading]] = {}
        self._values: dict[str, Reading | None] = {}

    def read(self) -> dict[str, Reading | None]:
        # The page and the display ask independently; load and rates need some time between two measurements.
        with self._lock:
            age = time.monotonic() - self._taken
            if age < REFRESH_SECONDS / 2:
                return self._values
            if age > STALE_SECONDS:
                # Otherwise the result would be the average since the last time somebody looked.
                self._processor, self._network, self._taken = _processor(), _traffic(), time.monotonic()
                self._history.clear()
                self._load = None
                time.sleep(0.3)
                # macOS renews its counters irregularly, sometimes only after more than half a second.
                for _ in range(5):
                    if _processor()[1] > self._processor[1]:
                        break
                    time.sleep(0.3)
            self._values = self._measure()
            # Recorded at an even pace, no matter how many ask; the tolerance allows for inexact timers.
            if self._taken - self._recorded >= REFRESH_SECONDS * 0.9:
                self._recorded = self._taken
                for name, reading in self._values.items():
                    if reading:
                        self._history.setdefault(name, deque(maxlen=HISTORY)).append(reading)
            return self._values

    def history(self, name: str) -> list[Reading]:
        """The last readings of a value, oldest first, without interruption."""
        with self._lock:
            return list(self._history.get(name, ()))

    def _measure(self) -> dict[str, Reading | None]:
        now = time.monotonic()
        traffic = _traffic()
        down = up = None
        if traffic and self._network:
            # Counters can start again, for example when an adapter is removed.
            down, up = (
                max(0, new - old) / (now - self._taken)
                for new, old in zip(traffic, self._network, strict=True)
            )
        self._network, self._taken = traffic, now
        busy, total = _processor()
        passed = total - self._processor[1]
        if passed > 0:
            self._load = min(1.0, max(0.0, (busy - self._processor[0]) / passed))
            self._processor = busy, total
        load = os.getloadavg()[0]
        return {
            "cpu": _percent(None if self._load is None else 100 * self._load),
            "memory": _percent(psutil.virtual_memory().percent),
            "disk": _percent(psutil.disk_usage(str(Path.home())).percent, 80, 92),
            "temperature": _degrees(self._cpu_temperature(), 80, 95),
            "sink": _degrees(self._smc.temperature(*SINK_SENSORS), 65, 80),
            "fan": self._fan(),
            "load": Reading(
                f"{load:.1f}", load / (os.cpu_count() or 1), _level(load / (os.cpu_count() or 1), 0.75, 1.5)
            ),
            "swap": _percent(psutil.swap_memory().percent, 50, 80),
            "battery": _battery(),
            "download": _rate(down),
            "upload": _rate(up),
            "uptime": _uptime(time.time() - psutil.boot_time()),
        }

    def _cpu_temperature(self) -> float | None:
        # psutil offers this on Linux only.
        sensors = getattr(psutil, "sensors_temperatures", dict)()
        for name in LINUX_CPU:
            values = [
                each.current for each in sensors.get(name, []) if each.current and 0 < each.current < 130
            ]
            if values:
                return max(values)
        return self._smc.temperature(*CPU_SENSORS)

    def _fan(self) -> Reading | None:
        speeds = [
            each.current for group in getattr(psutil, "sensors_fans", dict)().values() for each in group
        ]
        if speeds:
            return Reading(str(round(max(speeds))), amount=max(speeds))
        speed, most = self._smc.read("F0Ac"), self._smc.read("F0Mx")
        if speed is None:
            return None
        share = speed / most if most else None
        return Reading(str(round(speed)), share, _level(share, 0.6, 0.9) if share is not None else PLAIN)


def _processor() -> tuple[float, float]:
    """Seconds the processor was busy and seconds overall.

    psutil.cpu_percent() is no use here: it starts again at 0 in every thread.
    """
    times = psutil.cpu_times()
    # Linux counts the time of virtual machines twice, and waiting for a disk is not work.
    total = sum(times) - getattr(times, "guest", 0) - getattr(times, "guest_nice", 0)
    return total - times.idle - getattr(times, "iowait", 0), total


def _is_hardware(name: str) -> bool:
    """Whether a network adapter is a real one, not made up by containers, virtual machines or a VPN."""
    if LINUX_NETWORK.is_dir():
        return (LINUX_NETWORK / name / "device").exists()
    return name.startswith("en")  # The name of every wired, wireless and USB adapter on macOS.


def _traffic() -> tuple[int, int] | None:
    """Bytes received and sent so far, without the connections of this computer with itself."""
    found = {
        name: card for name, card in psutil.net_io_counters(pernic=True).items() if not name.startswith("lo")
    }
    # What passes a virtual adapter is either internal or counted again by a real one. Inside a container
    # there are only virtual ones.
    cards = [card for name, card in found.items() if _is_hardware(name)] or list(found.values())
    return (sum(card.bytes_recv for card in cards), sum(card.bytes_sent for card in cards)) if cards else None


def _battery() -> Reading | None:
    battery = getattr(psutil, "sensors_battery", lambda: None)()
    if battery is None:
        return None
    level = CRITICAL if battery.percent <= 15 else WARNING if battery.percent <= 30 else GOOD
    return Reading(f"{round(battery.percent)}%", battery.percent / 100, level)


def _uptime(seconds: float) -> Reading:
    hours = int(seconds // 3600)
    return Reading(f"{hours // 24}D" if hours >= 48 else f"{hours}H")


# --- Pages -----------------------------------------------------------------------------------------

LABELS = {
    "cpu": "CPU",
    "memory": "MEM",
    "disk": "DISK",
    "temperature": "TEMP",
    "sink": "SINK",
    "fan": "FAN",
    "load": "LOAD",
    "swap": "SWAP",
    "battery": "BAT",
    "download": "DOWN",
    "upload": "UP",
    "uptime": "ON",
}


def draw_page(
    names: Sequence[str],
    values: dict[str, Reading | None],
    size: tuple[int, int],
    font: str,
    colours: Colours = STANDARD,
) -> Image.Image:
    """One page with a row per value: name, value, and a bar below if the value has a maximum."""
    image = Image.new("RGB", size)
    pen = ImageDraw.Draw(image)
    large = font != "small"
    height = 16 if large else 8
    top = (size[1] - height * len(names)) // 2
    for name in names:
        # A sensor can fail for a moment; that must not look like zero.
        reading = values.get(name) or Reading("--")
        _write(pen, LABELS[name], 0, top, "small", colours[LABEL])
        width = pixelfont.layout(reading.text, font)[0]
        _write(pen, reading.text, size[0] - width, top + (6 if large else 0), font, colours[reading.level])
        if reading.share is not None:
            line = top + height - 2
            pen.line((0, line, size[0] - 1, line), fill=TRACK)
            length = math.ceil(min(1.0, max(0.0, reading.share)) * size[0])
            if length:
                pen.line((0, line, length - 1, line), fill=colours[reading.level])
        top += height
    return image


def draw_chart(
    name: str, history: Sequence[Reading], size: tuple[int, int], colours: Colours = STANDARD
) -> Image.Image:
    """One value with its recent course: a column per reading, the newest on the right."""
    image = Image.new("RGB", size)
    pen = ImageDraw.Draw(image)
    newest = history[-1] if history else Reading("--")
    _write(pen, LABELS[name], 0, 0, "small", colours[LABEL])
    width = pixelfont.layout(newest.text, "small")[0]
    _write(pen, newest.text, size[0] - width, 0, "small", colours[newest.level])
    shown = history[-size[0] :]
    # Values without a maximum are compared with the largest one visible.
    largest = max((each.amount or 0 for each in shown), default=0) or 1
    room = size[1] - 8
    for x, each in enumerate(shown, size[0] - len(shown)):
        share = each.share if each.share is not None else (each.amount or 0) / largest
        length = math.ceil(min(1.0, max(0.0, share)) * room)
        if length:
            pen.line((x, size[1] - length, x, size[1] - 1), fill=colours[each.level])
    return image


def _write(pen: ImageDraw.ImageDraw, text: str, x: int, y: int, font: str, colour: Colour) -> None:
    for left, top, edge in pixelfont.layout(text, font)[2]:
        pen.rectangle((x + left, y + top, x + left + edge - 1, y + top + edge - 1), fill=colour)


class Slideshow:
    """Pages of values that take turns."""

    def __init__(
        self,
        monitor: Monitor,
        names: Sequence[str],
        per_page: int,
        seconds: int,
        size: tuple[int, int],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if per_page not in PER_PAGE:
            raise ValueError("A page can show 1, 2 or 4 values")
        if not 2 <= seconds <= 600:
            raise ValueError("Pages must stay between 2 and 600 seconds")
        unknown = [name for name in names if name not in LABELS]
        if unknown:
            raise ValueError(f"Unknown value: {unknown[0]}")
        if not names:
            raise ValueError("Please choose at least one value")
        self._monitor, self._names, self._size = monitor, names, size
        self._per_page, self._seconds, self._clock = per_page, seconds, clock
        self._pages: list[Sequence[str]] = []
        self._start = clock()

    def picture(self, colours: Colours = STANDARD) -> tuple[Image.Image, float]:
        """The current page, and the seconds until it is worth asking again."""
        values = self._monitor.read()
        if not self._pages:
            present = [name for name in self._names if values.get(name)]
            if not present:
                raise ValueError("This computer does not provide any of the chosen values")
            count = self._per_page
            self._pages = [present[first : first + count] for first in range(0, len(present), count)]
        turn, passed = divmod(self._clock() - self._start, self._seconds)
        page = self._pages[int(turn) % len(self._pages)]
        if self._per_page == 1:
            image = draw_chart(page[0], self._monitor.history(page[0]), self._size, colours)
        else:
            image = draw_page(page, values, self._size, PER_PAGE[self._per_page], colours)
        return image, min(REFRESH_SECONDS, self._seconds - passed + 0.02)
