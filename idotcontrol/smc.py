"""Temperatures and fan speed of a Mac, read from its system management controller (SMC).

macOS has no public interface for them, and its own tool needs administrator rights. The SMC driver can be
read by everyone. This module only ever reads.
"""

from __future__ import annotations

import ctypes
import logging
import struct
import sys
from ctypes import c_size_t, c_uint8, c_uint16, c_uint32, c_void_p
from typing import Any

log = logging.getLogger(__name__)

READ_VALUE, READ_INFO = 5, 9
CALL = 2


class _Version(ctypes.Structure):
    _fields_ = [("numbers", c_uint8 * 4), ("release", c_uint16)]


class _Limits(ctypes.Structure):
    _fields_ = [("version", c_uint16), ("length", c_uint16), ("limits", c_uint32 * 3)]


class _Info(ctypes.Structure):
    _fields_ = [("size", c_uint32), ("type", c_uint32), ("attributes", c_uint8)]


class _Message(ctypes.Structure):
    _fields_ = [
        ("key", c_uint32),
        ("version", _Version),
        ("limits", _Limits),
        ("info", _Info),
        ("result", c_uint8),
        ("status", c_uint8),
        ("command", c_uint8),
        ("number", c_uint32),
        ("data", c_uint8 * 32),
    ]


def decode(kind: bytes, data: bytes) -> float | None:
    """Turn the bytes of a sensor into a number; None for types that are no measurements."""
    if kind == b"sp78" and len(data) == 2:
        return int.from_bytes(data, "big", signed=True) / 256
    if kind == b"fpe2" and len(data) == 2:
        return int.from_bytes(data, "big") / 4
    if kind == b"flt " and len(data) == 4:
        return struct.unpack("<f", data)[0]
    return None


class Smc:
    """The controller. On other systems, or if it cannot be opened, every value is None."""

    def __init__(self) -> None:
        self._iokit: Any = None
        self._connection = c_uint32()
        if sys.platform != "darwin":
            return
        try:
            self._open()
        except (OSError, AttributeError) as error:
            log.warning("The sensors of this Mac are not available: %s", error)
            self._iokit = None

    def _open(self) -> None:
        iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        system = ctypes.CDLL("/usr/lib/libSystem.dylib")
        iokit.IOServiceMatching.restype = c_void_p
        iokit.IOServiceGetMatchingService.argtypes = [c_uint32, c_void_p]
        iokit.IOServiceGetMatchingService.restype = c_uint32
        iokit.IOServiceOpen.argtypes = [c_uint32, c_uint32, c_uint32, ctypes.POINTER(c_uint32)]
        iokit.IOObjectRelease.argtypes = [c_uint32]
        iokit.IOConnectCallStructMethod.argtypes = [
            c_uint32,
            c_uint32,
            c_void_p,
            c_size_t,
            c_void_p,
            ctypes.POINTER(c_size_t),
        ]
        service = iokit.IOServiceGetMatchingService(0, iokit.IOServiceMatching(b"AppleSMC"))
        if not service:
            raise OSError("no controller found")
        task = c_uint32.in_dll(system, "mach_task_self_").value
        failed = iokit.IOServiceOpen(service, task, 0, ctypes.byref(self._connection))
        iokit.IOObjectRelease(service)
        if failed:
            raise OSError(f"error {failed & 0xFFFFFFFF:#x}")
        self._iokit = iokit

    def _call(self, message: _Message) -> _Message | None:
        answer = _Message()
        size = c_size_t(ctypes.sizeof(answer))
        failed = self._iokit.IOConnectCallStructMethod(
            self._connection,
            CALL,
            ctypes.byref(message),
            ctypes.sizeof(message),
            ctypes.byref(answer),
            ctypes.byref(size),
        )
        return None if failed or answer.result else answer

    def read(self, key: str) -> float | None:
        """The value of a sensor such as TC0P, None if this Mac does not have it."""
        if self._iokit is None:
            return None
        message = _Message(key=int.from_bytes(key.encode("ascii"), "big"), command=READ_INFO)
        info = self._call(message)
        if info is None:
            return None
        message.info.size, message.command = info.info.size, READ_VALUE
        answer = self._call(message)
        if answer is None:
            return None
        return decode(info.info.type.to_bytes(4, "big"), bytes(answer.data[: info.info.size]))

    def temperature(self, *keys: str) -> float | None:
        """The first sensor with a believable temperature; unconnected ones report -128, for example."""
        return next(
            (value for key in keys if (value := self.read(key)) is not None and 0 < value < 130), None
        )
