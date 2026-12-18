"""Global numeric-keypad detection using a low-level Windows keyboard hook."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from ctypes import wintypes
from typing import Callable, Iterable

log = logging.getLogger(__name__)

# Windows constants.
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
HC_ACTION = 0
VK_NUMLOCK = 0x90
VK_NUMPAD0 = 0x60
VK_NUMPAD1 = 0x61
VK_NUMPAD2 = 0x62
VK_NUMPAD3 = 0x63
VK_NUMPAD4 = 0x64
VK_NUMPAD5 = 0x65
VK_NUMPAD6 = 0x66
VK_NUMPAD7 = 0x67
VK_NUMPAD8 = 0x68
VK_NUMPAD9 = 0x69
NUMPAD_VK_CODES: tuple[int, ...] = tuple(range(VK_NUMPAD1, VK_NUMPAD9 + 1))
_QUIT_THREAD_MESSAGE = WM_QUIT

_NUMPAD_VK_TO_KEY: dict[int, int] = {
    VK_NUMPAD1 + offset: offset + 1 for offset in range(9)
}


class HookError(RuntimeError):
    """The Windows keyboard hook could not be installed or stopped."""


class ShortcutGate:
    """Pure matching logic for numpad key events.

    ``handle`` returns True when the event must be swallowed. Top-row numbers
    and NumLock-off events are never swallowed.

    While shortcuts are active, the nine numpad keys are *captured*: an
    assigned, enabled key triggers its shortcut; a disabled or empty key is
    swallowed and does nothing. When paused, no keys are captured, so the whole
    keypad types normally again. ``active_keys`` is the subset that launches.
    """

    def __init__(
        self,
        on_trigger: Callable[[int], None],
        active_keys: Iterable[int] = (),
        captured_keys: Iterable[int] | None = None,
    ) -> None:
        self._on_trigger = on_trigger
        self._active_keys: set[int] = {key for key in active_keys if key in range(1, 10)}
        self._captured_keys: set[int] = (
            set(range(1, 10))
            if captured_keys is None
            else {key for key in captured_keys if key in range(1, 10)}
        )
        self._pressed: set[int] = set()
        self._lock = threading.Lock()

    def set_active_keys(self, keys: Iterable[int]) -> None:
        with self._lock:
            self._active_keys = {key for key in keys if key in range(1, 10)}

    def set_captured_keys(self, keys: Iterable[int]) -> None:
        new_keys = {key for key in keys if key in range(1, 10)}
        with self._lock:
            self._captured_keys = new_keys
            # If capture stops while a key is held (pause), stop swallowing it.
            for key in tuple(self._pressed):
                if key not in new_keys:
                    self._pressed.discard(key)

    def reset_pressed(self) -> None:
        with self._lock:
            self._pressed.clear()

    def handle(self, vk_code: int, is_keydown: bool, numlock_on: bool) -> bool:
        key = _NUMPAD_VK_TO_KEY.get(vk_code)
        if key is None:
            # This includes top-row 1-9 (0x31-0x39), navigation keys and NumLock.
            if vk_code == VK_NUMLOCK:
                with self._lock:
                    self._pressed.clear()
            return False

        trigger = False
        swallow = False
        first_press = False
        with self._lock:
            captured = key in self._captured_keys
            if is_keydown:
                if numlock_on and captured:
                    swallow = True
                    if key not in self._pressed:
                        self._pressed.add(key)
                        first_press = True
                        # A captured but inactive key is swallowed and does nothing.
                        trigger = key in self._active_keys
                # Auto-repeat events are swallowed but never trigger twice.
            else:
                if key in self._pressed:
                    self._pressed.discard(key)
                    swallow = True

        if first_press:
            if trigger:
                log.info("Numpad %s matches an enabled shortcut", key)
            else:
                log.info("Numpad %s has no enabled shortcut; key swallowed", key)

        if trigger:
            try:
                self._on_trigger(key)
            except Exception:  # Never let a callback break the hook chain.
                log.exception("Shortcut trigger callback failed for key %s", key)
        return swallow


if sys.platform == "win32":
    LRESULT = ctypes.c_ssize_t
    ULONG_PTR = ctypes.c_size_t
    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    HHOOK = ctypes.c_void_p

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    HOOKPROC_TYPE = HOOKPROC
    HHOOK_TYPE = HHOOK
    KBDLLHOOKSTRUCT_TYPE = KBDLLHOOKSTRUCT
else:  # pragma: no cover - allows imports and unit tests on other systems
    LRESULT = ctypes.c_ssize_t
    ULONG_PTR = ctypes.c_size_t

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    HOOKPROC_TYPE = None
    HHOOK_TYPE = ctypes.c_void_p
    KBDLLHOOKSTRUCT_TYPE = KBDLLHOOKSTRUCT


def _load_user32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int,
        HOOKPROC_TYPE,
        wintypes.HINSTANCE,
        wintypes.DWORD,
    ]
    user32.SetWindowsHookExW.restype = HHOOK_TYPE
    user32.UnhookWindowsHookEx.argtypes = [HHOOK_TYPE]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    user32.CallNextHookEx.argtypes = [
        HHOOK_TYPE,
        ctypes.c_int,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.CallNextHookEx.restype = LRESULT
    user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.PostThreadMessageW.argtypes = [
        wintypes.DWORD,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostThreadMessageW.restype = wintypes.BOOL
    user32.GetKeyState.argtypes = [ctypes.c_int]
    user32.GetKeyState.restype = ctypes.c_short
    return user32


class KeyboardHook:
    """Runs a WH_KEYBOARD_LL hook on its own message-loop thread."""

    def __init__(
        self,
        on_shortcut: Callable[[int], None],
        active_keys: Iterable[int] = (),
        *,
        user32_factory: Callable[[], object] | None = None,
    ) -> None:
        self.gate = ShortcutGate(on_shortcut, active_keys)
        self._user32_factory = user32_factory
        self._user32 = None
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._hook_handle = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._error: str | None = None
        self._hook_proc = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive() and self._hook_handle)

    def set_active_keys(self, keys: Iterable[int]) -> None:
        self.gate.set_active_keys(keys)

    def set_captured_keys(self, keys: Iterable[int]) -> None:
        """Choose which numpad keys are swallowed. Empty set releases the keypad."""
        self.gate.set_captured_keys(keys)

    def start(self, timeout: float = 5.0) -> None:
        if sys.platform != "win32":
            raise HookError("Global keyboard shortcuts are supported on Windows only.")
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._ready.clear()
            self._error = None
            self._hook_handle = None
            self._thread_id = None
            self._thread = threading.Thread(
                target=self._run, name="KeyBoredKeyboardHook", daemon=True
            )
            self._thread.start()
            thread = self._thread

        if not self._ready.wait(timeout):
            raise HookError(
                "The keyboard hook did not start in time. Restart KeyBored and try again."
            )
        if self._error:
            thread.join(timeout=1.0)
            raise HookError(self._error)
        log.info("Keyboard hook started")

    def stop(self, timeout: float = 3.0) -> None:
        with self._lock:
            thread = self._thread
            thread_id = self._thread_id
            user32 = self._user32
            hook_handle = self._hook_handle
        if thread is None:
            return
        if thread.is_alive() and thread_id is not None and user32 is not None:
            user32.PostThreadMessageW(thread_id, _QUIT_THREAD_MESSAGE, 0, 0)
        thread.join(timeout=timeout)
        if thread.is_alive():
            # The message loop did not wake up. Remove the hook directly as a fallback.
            if user32 is not None and hook_handle:
                user32.UnhookWindowsHookEx(hook_handle)
            thread.join(timeout=1.0)
        with self._lock:
            self._hook_handle = None
            self._thread = None
            self._thread_id = None
            self._user32 = None
        if thread.is_alive():
            raise HookError("The keyboard hook could not be stopped cleanly.")
        log.info("Keyboard hook stopped")

    def _run(self) -> None:
        user32 = None
        kernel32 = None
        hook_handle = None
        try:
            factory = self._user32_factory or _load_user32
            user32 = factory()
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentThreadId.argtypes = []
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD
            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE

            def hook_proc(n_code: int, w_param: int, l_param: int) -> int:
                if n_code == HC_ACTION and l_param:
                    try:
                        info = ctypes.cast(
                            l_param, ctypes.POINTER(KBDLLHOOKSTRUCT_TYPE)
                        ).contents
                        if info.vkCode in _NUMPAD_VK_TO_KEY or info.vkCode == VK_NUMLOCK:
                            key = _NUMPAD_VK_TO_KEY.get(info.vkCode)
                            if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                                numlock_on = bool(user32.GetKeyState(VK_NUMLOCK) & 1)
                                if key is not None:
                                    log.info(
                                        "Numpad %s key down (vk=0x%02X, NumLock %s)",
                                        key,
                                        info.vkCode,
                                        "on" if numlock_on else "off",
                                    )
                                else:
                                    log.debug(
                                        "NumLock key down (state %s)",
                                        "on" if numlock_on else "off",
                                    )
                                if self.gate.handle(info.vkCode, True, numlock_on):
                                    return 1
                            elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                                if key is not None:
                                    log.debug("Numpad %s key up", key)
                                # Swallow key-up only for keys captured on key-down.
                                if self.gate.handle(info.vkCode, False, True):
                                    return 1
                    except Exception:
                        log.exception("Keyboard hook callback failed")
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            self._hook_proc = HOOKPROC_TYPE(hook_proc)
            thread_id = kernel32.GetCurrentThreadId()
            module_handle = kernel32.GetModuleHandleW(None)
            hook_handle = user32.SetWindowsHookExW(
                WH_KEYBOARD_LL, self._hook_proc, module_handle, 0
            )
            if not hook_handle:
                error_code = ctypes.get_last_error()
                detail = ctypes.FormatError(error_code).strip() if error_code else ""
                self._error = (
                    "KeyBored could not start global keyboard detection."
                    + (f" Windows error: {detail}" if detail else "")
                )
                return

            with self._lock:
                self._thread_id = thread_id
                self._hook_handle = hook_handle
                self._user32 = user32
            log.info("WH_KEYBOARD_LL installed (thread id %s)", thread_id)
            self._ready.set()

            message = wintypes.MSG()
            while True:
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result == 0 or result == -1:
                    break
        except Exception as exc:  # Startup failure must reach the UI, not kill the app.
            self._error = f"KeyBored could not start global keyboard detection. {exc}"
            log.exception("Keyboard hook startup error")
        finally:
            if hook_handle and user32 is not None:
                try:
                    user32.UnhookWindowsHookEx(hook_handle)
                except Exception:
                    log.exception("Could not unregister keyboard hook")
            with self._lock:
                self._hook_handle = None
                self._user32 = None
                self._thread_id = None
            self.gate.reset_pressed()
            self._ready.set()
            
