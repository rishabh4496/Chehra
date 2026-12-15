"""Minimal Windows CUDA driver access for hardware qualification."""

import ctypes as c
import os
from contextlib import contextmanager

from .scheduler import CudaOutOfMemory


class CudaError(OSError):
    def __init__(self, operation: str, code: int):
        super().__init__(f"{operation} returned CUDA status {code}")


class CudaDevice:
    def __init__(self, ordinal: int = 0):
        if os.name != "nt":
            raise OSError("CUDA driver probe is implemented for Windows")
        self.library = c.WinDLL("nvcuda.dll", winmode=0x800)  # Search System32 only.
        self._call("cuInit", c.c_uint(0))
        self.device = c.c_int()
        self._call("cuDeviceGet", c.byref(self.device), c.c_int(ordinal))

    def _call(self, operation: str, *args) -> None:
        try:
            function = getattr(self.library, operation)
        except AttributeError as exc:
            raise OSError(f"CUDA entry point unavailable: {operation}") from exc
        result = function(*args)
        if result == 2:
            raise CudaOutOfMemory(operation)
        if result != 0:
            raise CudaError(operation, result)

    def name(self) -> str:
        name = c.create_string_buffer(256)
        self._call("cuDeviceGetName", name, c.c_int(len(name)), self.device)
        return name.value.decode("utf-8", errors="replace")

    @contextmanager
    def context(self):
        handle = c.c_void_p()
        self._call("cuDevicePrimaryCtxRetain", c.byref(handle), self.device)
        try:
            self._call("cuCtxPushCurrent_v2", handle)
            try:
                yield
            finally:
                self._call("cuCtxPopCurrent_v2", c.byref(handle))
        finally:
            self._call("cuDevicePrimaryCtxRelease_v2", self.device)

    def memory(self) -> tuple[int, int]:
        """Return free and total VRAM bytes for this device's active context."""
        with self.context():
            free, total = c.c_size_t(), c.c_size_t()
            self._call("cuMemGetInfo_v2", c.byref(free), c.byref(total))
            return free.value, total.value

    def transfer_sample(self) -> bytes:
        """Fill and copy 16 bytes on an active CUDA context."""
        size = c.c_size_t(16)
        device_ptr = c.c_uint64()
        self._call("cuMemAlloc_v2", c.byref(device_ptr), size)
        try:
            self._call("cuMemsetD8_v2", device_ptr, c.c_ubyte(165), size)
            result = c.create_string_buffer(size.value)
            self._call("cuMemcpyDtoH_v2", result, device_ptr, size)
            return result.raw
        finally:
            self._call("cuMemFree_v2", device_ptr)
