"""Single-instance guard so two hooks never launch the same shortcut twice."""

from __future__ import annotations

import ctypes
import sys

ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    def __init__(self, name: str = r"Local\KeyBored.SingleInstance") -> None:
        self.name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        """Return True when this is the only running copy."""
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        handle = kernel32.CreateMutexW(None, False, self.name)
        if not handle:
            # If the mutex cannot be created, let the application try to run.
            return True
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None or sys.platform != "win32":
            self._handle = None
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.CloseHandle(self._handle)
        self._handle = None

    def __enter__(self) -> "SingleInstance":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()
