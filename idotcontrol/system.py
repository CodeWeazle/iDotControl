"""What the operating system knows: the user's date format, and where settings are kept."""

from __future__ import annotations

import json
import locale
import logging
import os
import re
import sys
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ISO = "y-MM-dd"


class Settings:
    """Values that survive a restart, in one JSON file. Without a path they are only kept in memory."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.values: dict[str, Any] = {}
        if path and path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                self.values = loaded if isinstance(loaded, dict) else {}
            except ValueError:
                log.warning("Ignoring unreadable settings file %s", path)

    def set(self, key: str, value: Any) -> None:
        """Store a value, or remove it when it is None."""
        if self.values.get(key) == value:
            return
        if value is None:
            del self.values[key]
        else:
            self.values[key] = value
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Written aside and then renamed, so that a crash cannot leave half a file.
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.values, indent=2), encoding="utf-8")
            os.replace(temporary, self.path)


def _mac_formatter() -> Any:
    """A date formatter that follows the settings of macOS, or None on other systems."""
    if sys.platform != "darwin":
        return None
    try:
        from Foundation import NSDateFormatter
    except ImportError:
        log.warning("The date settings of macOS are not available")
        return None
    return NSDateFormatter.alloc().init()


def _linux_setting(name: str) -> str | None:
    """One entry of the system's time settings, or None when no language is set."""
    previous = locale.setlocale(locale.LC_TIME)
    try:
        if locale.setlocale(locale.LC_TIME, "") in ("C", "POSIX", "C.UTF-8"):
            return None
        return locale.nl_langinfo(getattr(locale, name))
    except locale.Error:
        return None
    finally:
        locale.setlocale(locale.LC_TIME, previous)


@lru_cache(maxsize=1)
def date_pattern() -> str:
    """The short date format from the system settings, written like dd/MM/y. Read once per start."""
    if formatter := _mac_formatter():
        formatter.setDateStyle_(1)  # NSDateFormatterShortStyle
        return str(formatter.dateFormat())
    setting = _linux_setting("D_FMT")
    return from_strftime(setting) if setting else ISO


@lru_cache(maxsize=7)
def _weekday_name(number: int) -> str:
    """Short name of a weekday in the language of the system, Sunday is 0."""
    if formatter := _mac_formatter():
        return str(formatter.shortWeekdaySymbols()[number])
    return _linux_setting(f"ABDAY_{number + 1}") or ""


def weekday(day: date) -> str:
    """Two or three capital letters for a weekday, in English if the language needs other letters."""
    plain = unicodedata.normalize("NFKD", _weekday_name(day.isoweekday() % 7)).encode("ascii", "ignore")
    name = re.sub(r"[^A-Z]", "", plain.decode().upper())[:3]
    return name or ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")[day.isoweekday() % 7]


def from_strftime(pattern: str) -> str:
    """Translate a format such as %d/%m/%Y into the notation dd/MM/y."""
    pattern = re.sub(r"%[-_EO]", "%", pattern)
    for code, meaning in {"%D": "%m/%d/%y", "%F": "%Y-%m-%d", "%e": "%d"}.items():
        pattern = pattern.replace(code, meaning)
    for code, meaning in {"%d": "dd", "%m": "MM", "%Y": "y", "%y": "y"}.items():
        pattern = pattern.replace(code, meaning)
    return pattern


def format_date(day: date, pattern: str) -> str:
    """Write a date on two lines, day and month apart from the year, in the order of the pattern."""
    match = re.search(r"(d+|M+)([^dMy]*)(d+|M+)", pattern)
    if not match or match[1][0] == match[3][0] or "y" not in pattern:
        return format_date(day, ISO)
    first, between, second = match.groups()
    separator = between.strip(" '")[:1]
    if separator not in ("/", ".", "-"):
        separator = "/"

    def number(field: str) -> str:
        value = day.day if field[0] == "d" else day.month
        return f"{value:02d}" if len(field) > 1 else str(value)

    # Where dots are used they mark ordinal numbers, so the second one gets a dot as well.
    short = number(first) + separator + number(second) + ("." if separator == "." else "")
    lines = [short, str(day.year)]
    return "\n".join(reversed(lines) if pattern.index("y") < match.start() else lines)
