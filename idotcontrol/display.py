"""The display as an object. Start here when adding your own functions: show_frames() takes any pixels."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime

from PIL import Image

from . import protocol, render
from .link import Found, Link, LinkError

log = logging.getLogger(__name__)

COMMAND_TIMEOUT = 1.5
UPLOAD_TIMEOUT = 6.0
FRAME_TIMEOUT = 1.5
SETTLE_TIME = 1.0
"""Uploads right after connecting sometimes make the display drop the connection."""


class DisplayError(Exception):
    """The display refused a command or an upload."""


class NoAnswer(DisplayError):
    """The display did not confirm an upload."""


class Display:
    """One display. Operations run strictly one after another; a lost connection is restored on use."""

    def __init__(self, link: Link, settle: float = SETTLE_TIME) -> None:
        self.link = link
        self.dropped = 0
        """Uploads that had to be repeated."""
        self._settle = settle
        self.address: str | None = None
        self.name: str | None = None
        self.info: protocol.DeviceInfo | None = None
        self.size: render.Size = (32, 32)
        self.correction = render.Correction()
        self.progress: float | None = None
        """Share of the running upload that has been confirmed, None when nothing is being uploaded."""
        self._answers: asyncio.Queue[bytes] = asyncio.Queue()
        self._lock = asyncio.Lock()
        self._drawing = False

    @property
    def drawing(self) -> bool:
        """Whether the display is in the live drawing mode."""
        return self._drawing and self.connected

    # --- Connection --------------------------------------------------------------------------------

    @property
    def connected(self) -> bool:
        return self.link.connected

    async def scan(self, seconds: float = 5) -> list[Found]:
        async with self._lock:
            return await self.link.scan(seconds)

    async def connect(self, address: str) -> None:
        async with self._lock:
            await self._connect(address)

    async def _connect(self, address: str) -> None:
        self.name = await self.link.connect(address, self._answers.put_nowait)
        self.address = address
        self._drawing = False
        self.info = await self._set_time()
        if self.info and self.info.size:
            self.size = self.info.size
        await asyncio.sleep(self._settle)

    async def disconnect(self) -> None:
        async with self._lock:
            self.address = None
            await self.link.disconnect()

    async def _ready(self) -> None:
        if not self.link.connected:
            if self.address is None:
                raise LinkError("No display is connected")
            log.info("Connection lost, reconnecting")
            await self._connect(self.address)

    # --- Commands ----------------------------------------------------------------------------------

    async def send(self, data: bytes) -> None:
        """Send a short command. Leaves the drawing mode first, as nothing else is shown while it is on."""
        async with self._lock:
            await self._ready()
            await self._leave_drawing()
            await self._command(data)

    async def stream(self, data: bytes) -> None:
        """Send one step of a continuous flow, such as sound levels, without waiting for an answer."""
        async with self._lock:
            await self._ready()
            await self._leave_drawing()
            await self.link.write(data, confirm=False)

    async def set_time(self) -> None:
        async with self._lock:
            await self._ready()
            await self._set_time()

    async def _set_time(self) -> protocol.DeviceInfo | None:
        self._drain()
        await self.link.write(protocol.set_time(datetime.now()))
        answer = await self._answer(
            lambda data: protocol.parse_device_info(data) is not None, COMMAND_TIMEOUT
        )
        return protocol.parse_device_info(answer) if answer else None

    async def _command(self, data: bytes) -> None:
        self._drain()
        await self.link.write(data)
        answer = await self._answer(
            lambda reply: len(reply) >= 5 and reply[2:4] == data[2:4], COMMAND_TIMEOUT
        )
        if answer is None:
            # Not an error: some commands are never acknowledged, depending on the firmware.
            log.info("No acknowledgement for %s", data.hex(" "))
        elif answer[4] == 0 and data != protocol.freeze():
            raise DisplayError("The display rejected this setting")

    async def _leave_drawing(self) -> None:
        if self._drawing:
            try:
                await self._command(protocol.diy_mode(False))
            except DisplayError:
                log.info("The display cannot keep the picture when the drawing mode ends")
                await self._command(protocol.diy_mode(False, keep=False))
            self._drawing = False

    # --- Pixels ------------------------------------------------------------------------------------

    async def draw(self, image: Image.Image) -> None:
        """Show one frame through the live drawing mode, the fastest way to change the picture."""
        chunks = protocol.diy_chunks(self._pixels(image))
        async with self._lock:
            await self._upload_safely(chunks, protocol.TYPE_DIY)

    async def show_frames(
        self, frames: Sequence[render.Frame], slot: int | None = None, seconds: int = 5
    ) -> None:
        """Show a picture or animation, or store it in a slot (0-11) for the display's own slideshow."""
        if slot is not None and not 0 <= slot < protocol.SLOT_COUNT:
            raise ValueError(f"slot must be between 0 and {protocol.SLOT_COUNT - 1}")
        target = protocol.SLOT_SHOW_NOW if slot is None else slot
        if len(frames) == 1:
            kind, payload = protocol.TYPE_IMAGE, self._pixels(frames[0].image)
        else:
            kind, payload = protocol.TYPE_GIF, await asyncio.to_thread(self._gif, frames)
        await self._media(protocol.media_chunks(payload, kind, target, seconds), kind)

    async def show_text(self, packet: bytes) -> None:
        """Send a packet built by protocol.text_packet()."""
        await self._media([packet], protocol.TYPE_TEXT)

    async def _media(self, chunks: Sequence[bytes], kind: int) -> None:
        async with self._lock:
            await self._upload_safely(chunks, kind)

    async def _upload_safely(self, chunks: Sequence[bytes], kind: int) -> None:
        """Upload, and repeat once from the start if the connection breaks or the display stays silent."""
        try:
            await self._prepare_and_upload(chunks, kind)
        except (LinkError, NoAnswer) as error:
            if self.address is None:
                raise
            log.warning("%s; trying again", error)
            self.dropped += 1
            await self._prepare_and_upload(chunks, kind)

    async def _prepare_and_upload(self, chunks: Sequence[bytes], kind: int) -> None:
        await self._ready()
        if kind != protocol.TYPE_DIY:
            await self._leave_drawing()
        elif not self._drawing:
            await self._command(protocol.diy_mode(True))
            self._drawing = True
        await self._upload(chunks, kind)

    def _gif(self, frames: Sequence[render.Frame]) -> bytes:
        return render.encode_gif([render.Frame(self._corrected(f.image), f.duration_ms) for f in frames])

    def _pixels(self, image: Image.Image) -> bytes:
        return self._corrected(image).tobytes()

    def _corrected(self, image: Image.Image) -> Image.Image:
        if image.size != self.size:
            raise ValueError(f"The picture is {image.size}, the display needs {self.size}")
        return self.correction.apply(image)

    async def _upload(self, chunks: Sequence[bytes], kind: int) -> None:
        # The display confirms live frames as a whole, so their packets need no confirmation of their own.
        live = kind == protocol.TYPE_DIY
        self.progress = None if live else 0.0
        try:
            for number, chunk in enumerate(chunks, start=1):
                # Drained before the write, not after it: the answer can arrive before write() returns.
                self._drain()
                await self.link.write(chunk, confirm=not live)
                answer = await self._answer(
                    lambda reply: len(reply) >= 5 and reply[2:4] == bytes((kind, 0)),
                    FRAME_TIMEOUT if live else UPLOAD_TIMEOUT,
                )
                if answer is None:
                    raise NoAnswer("The display did not confirm the upload")
                if not live:
                    if answer[4] == 0:
                        raise DisplayError("The display rejected the upload, please try again")
                    if answer[4] == 2:
                        raise DisplayError("The display has no space left for this upload")
                    if answer[4] == 3:
                        return  # Finished, possibly early because the display already has this content.
                    self.progress = number / len(chunks)
        finally:
            self.progress = None

    # --- Answers -----------------------------------------------------------------------------------

    def _drain(self) -> None:
        while not self._answers.empty():
            self._answers.get_nowait()

    async def _answer(self, wanted, seconds: float) -> bytes | None:
        """Wait for the first notification that matches, skipping others; None when time runs out."""
        try:
            async with asyncio.timeout(seconds):
                while True:
                    data = await self._answers.get()
                    log.debug("Received %s", data.hex(" "))
                    if wanted(data):
                        return data
        except TimeoutError:
            return None
