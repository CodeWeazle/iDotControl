"""Links to a display: real Bluetooth, and a simulator for use without hardware."""

from __future__ import annotations

import asyncio
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError

from . import protocol

Notify = Callable[[bytes], None]


class LinkError(Exception):
    """The display cannot be reached, or the connection broke."""


@dataclass(frozen=True)
class Found:
    address: str
    name: str
    rssi: int | None


class Link(Protocol):
    @property
    def connected(self) -> bool: ...

    async def scan(self, seconds: float) -> list[Found]: ...

    async def connect(self, address: str, notify: Notify) -> str:
        """Connect and return the name of the display."""
        ...

    async def disconnect(self) -> None: ...

    async def write(self, data: bytes, confirm: bool = True) -> None:
        """Send data. Without confirm it is twice as fast, but lost packets go unnoticed here."""
        ...


class BleLink:
    """Bluetooth Low Energy through bleak: CoreBluetooth on macOS, BlueZ on Linux."""

    def __init__(self) -> None:
        self._client: BleakClient | None = None
        self._seen: dict[str, BLEDevice] = {}

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    async def scan(self, seconds: float) -> list[Found]:
        try:
            results = await BleakScanner.discover(seconds, return_adv=True)
        except (BleakError, OSError) as error:
            raise LinkError(f"Bluetooth is not available: {error}") from error
        found = []
        for device, advert in results.values():
            name = advert.local_name or device.name or ""
            if name.startswith(protocol.NAME_PREFIXES):
                self._seen[device.address] = device
                found.append(Found(device.address, name, advert.rssi))
        return sorted(found, key=lambda item: item.rssi or -999, reverse=True)

    async def connect(self, address: str, notify: Notify) -> str:
        await self.disconnect()
        if address not in self._seen:
            await self.scan(6)
        device = self._seen.get(address)
        if device is None:
            raise LinkError("Display not found. Is it switched on, and is the phone app closed?")
        client = BleakClient(device, timeout=15)
        try:
            await client.connect()
            await client.start_notify(protocol.NOTIFY_UUID, lambda _, data: notify(bytes(data)))
        except (BleakError, OSError, TimeoutError) as error:
            self._seen.pop(address, None)
            if client.is_connected:
                await client.disconnect()
            raise LinkError(f"Could not connect: {error or 'no answer from the display'}") from error
        self._client = client
        return device.name or address

    async def disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None and client.is_connected:
            try:
                await client.disconnect()
            except (BleakError, OSError) as error:
                raise LinkError(f"Could not disconnect: {error}") from error

    async def write(self, data: bytes, confirm: bool = True) -> None:
        client = self._client
        if client is None or not client.is_connected:
            raise LinkError("The display is not connected")
        try:
            characteristic = client.services.get_characteristic(protocol.WRITE_UUID)
            if characteristic is None:
                raise LinkError("This device is not an iDotMatrix display")
            size = min(509, characteristic.max_write_without_response_size)
            for offset in range(0, len(data), size):
                await client.write_gatt_char(characteristic, data[offset : offset + size], response=confirm)
        except (BleakError, OSError) as error:
            raise LinkError(f"Bluetooth transfer failed: {error}") from error


class SimulatedLink:
    """Behaves like a 32x32 display and records what it receives."""

    ADDRESS = "simulator"

    def __init__(self, delay: float = 0.01) -> None:
        self.written: list[bytes] = []
        self.uploads: list[tuple[int, int, bytes]] = []
        """Complete uploads as (type, slot, payload)."""
        self._notify: Notify | None = None
        self._partial = b""
        self._delay = delay

    @property
    def connected(self) -> bool:
        return self._notify is not None

    async def scan(self, seconds: float) -> list[Found]:
        await asyncio.sleep(self._delay)
        return [Found(self.ADDRESS, "IDM-SIMULATOR", -40)]

    async def connect(self, address: str, notify: Notify) -> str:
        if address != self.ADDRESS:
            raise LinkError("Display not found")
        self._notify = notify
        return "IDM-SIMULATOR"

    async def disconnect(self) -> None:
        self._notify = None

    async def write(self, data: bytes, confirm: bool = True) -> None:
        if self._notify is None:
            raise LinkError("The display is not connected")
        await asyncio.sleep(self._delay)
        self.written.append(data)
        if data[2:4] not in (b"\x00\x02", b"\x01\x02"):  # Sound data is not acknowledged.
            self._notify(self._answer(data))

    def _answer(self, data: bytes) -> bytes:
        kind, sub = data[2], data[3]
        if (kind, sub) == (1, 0x80):
            return bytes((9, 0, 1, 0x80, 1, 0, 1, 3, 0))
        is_upload = sub == 0 and kind <= protocol.TYPE_TEXT and len(data) > 9
        if not is_upload:
            return bytes((5, 0, kind, sub, 1))
        header = 9 if kind == protocol.TYPE_DIY else 16
        total = struct.unpack_from("<I", data, 5)[0]
        self._partial = data[header:] if data[4] == 0 else self._partial + data[header:]
        if len(self._partial) < total:
            return bytes((5, 0, kind, 0, 2 if kind == protocol.TYPE_DIY else 1))
        if kind != protocol.TYPE_DIY and zlib.crc32(self._partial) != struct.unpack_from("<I", data, 9)[0]:
            return bytes((5, 0, kind, 0, 0))
        slot = protocol.SLOT_SHOW_NOW if kind == protocol.TYPE_DIY else data[15]
        self.uploads.append((kind, slot, self._partial))
        return bytes((5, 0, kind, 0, 1 if kind == protocol.TYPE_DIY else 3))
