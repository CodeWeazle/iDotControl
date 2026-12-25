"""Short messages: shown one after another for a limited time, then whatever was there before continues."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from . import protocol, render
from .display import DisplayError
from .link import LinkError

log = logging.getLogger(__name__)

MIN_SECONDS, MAX_SECONDS, DEFAULT_SECONDS = 2, 60, 10
MAX_WAITING = 5
DEFAULT_COLOUR = "#ffb000"
SCROLL_HEIGHT, SCROLL_SPEED = 16, 40

Step = Callable[[], Awaitable[Any]]


@dataclass(eq=False)
class Message:
    frames: list[render.Frame]
    seconds: float
    shown: asyncio.Future[None] = field(default_factory=lambda: asyncio.get_running_loop().create_future())
    """Done as soon as the message is on the display, or could not be shown."""

    def finish(self, error: Exception | None = None) -> None:
        # Whoever was waiting may have given up.
        if self.shown.done():
            return
        if error is None:
            self.shown.set_result(None)
        else:
            self.shown.set_exception(error)
            self.shown.exception()  # Nobody waits for a queued message, which is not a mistake.


def compose(
    text: str, seconds: int, colour: protocol.Colour, size: render.Size
) -> tuple[list[render.Frame], float]:
    """Pictures and seconds: a short text fills the screen, a longer one scrolls through at least once."""
    text = " ".join(text.split())
    if not text:
        raise ValueError("Please enter a text")
    if len(text) > render.MAX_TEXT:
        raise ValueError(f"A message can have up to {render.MAX_TEXT} characters")
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise ValueError(f"A message can be shown for {MIN_SECONDS} to {MAX_SECONDS} seconds")
    black = (0, 0, 0)
    try:
        image = render.text_static(text, size, render.DEFAULT_FONT, colour, black)
    except ValueError:  # Too long to be readable without scrolling.
        frames = render.text_scroll(
            text, size, render.DEFAULT_FONT, colour, black, SCROLL_HEIGHT, SCROLL_SPEED
        )
        once = sum(frame.duration_ms for frame in frames) / 1000
        return frames, once * math.ceil(seconds / once)
    return [render.Frame(image, 0)], seconds


class Messages:
    """The queue. It borrows the display from what is being shown, and gives it back afterwards."""

    def __init__(self, show: Callable[[Message], Awaitable[None]], take_over: Callable[[], Awaitable[Step]]):
        self.turn = asyncio.Lock()
        """Held by whoever changes what the display shows."""
        self.holding = False
        """Whether steps of a continuous flow, such as music, have to wait for the end of the messages."""
        self._show = show
        self._take_over = take_over
        """Stops what is being shown and returns the way back to it."""
        self._waiting: deque[Message] = deque()
        self._wake = asyncio.Event()
        self._dismissed = False
        self._held: Step | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    async def add(self, message: Message) -> bool:
        """Show a message, and wait until it is visible. False if others come first; it is queued then."""
        if len(self._waiting) >= MAX_WAITING:
            raise ValueError("Too many messages are waiting already, please try again later")
        self._waiting.append(message)
        if self.active:
            return False
        self._task = asyncio.create_task(self._run())
        await message.shown
        return True

    def dismiss(self) -> None:
        """Something else has been chosen and is visible already, so there is nothing to go back to."""
        self._dismissed = True
        self.holding = False
        self._wake.set()

    def hold(self, step: Step) -> None:
        """Remember what a continuous flow wants to show; only the latest step matters."""
        self._held = step

    async def end(self) -> None:
        """Drop everything and go back at once, because the program ends."""
        while self._waiting:
            self._waiting.popleft().finish(LinkError("iDotControl is being closed"))
        self._wake.set()
        if self._task:
            await self._task

    async def _run(self) -> None:
        # Messages that are left after something else was chosen interrupt that in turn.
        while self._waiting:
            await self._round()

    async def _round(self) -> None:
        self._wake.clear()
        self._dismissed = False
        self._held = None
        self.holding = True
        async with self.turn:
            go_back = await self._take_over()
        while self._waiting and not self._wake.is_set():
            async with self.turn:
                if self._dismissed or not self._waiting:
                    break
                message = self._waiting.popleft()
                try:
                    await self._show(message)
                except (LinkError, DisplayError) as error:
                    log.warning("A message could not be shown: %s", error)
                    message.finish(error)
                    continue
            message.finish()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), message.seconds)
        async with self.turn:
            # From here on new steps wait for the turn instead of being held, so that none gets lost.
            self.holding = False
            if not self._dismissed:
                await self._continue(go_back)

    async def _continue(self, go_back: Step) -> None:
        if self._held:
            try:
                await self._held()
                return
            except (LinkError, DisplayError, ValueError) as error:
                log.warning("Going back to what was shown before the message: %s", error)
        await go_back()


@dataclass
class Countdown:
    """Follows the countdown of the display, which cannot be asked for the time that is left."""

    left: float = 0
    since: float | None = None
    """When it last began to run, None while it is paused."""

    def change(self, mode: int, seconds: int) -> None:
        """Mode as in protocol.countdown()."""
        now = time.monotonic()
        self.left = self.remaining(now)
        if mode in (0, 1):
            self.left = seconds
        self.since = now if mode in (1, 3) else None

    def remaining(self, now: float | None = None) -> float:
        if self.since is None:
            return self.left
        return max(0.0, self.left - ((now or time.monotonic()) - self.since))

    def commands(self) -> list[bytes]:
        """What sets the display to the present state. The last second is repeated to make the end visible."""
        if not self.since and not self.left:
            return [protocol.countdown(0)]
        start = protocol.countdown(1, *divmod(max(1, math.ceil(self.remaining())), 60))
        return [start] if self.since else [start, protocol.countdown(2)]
