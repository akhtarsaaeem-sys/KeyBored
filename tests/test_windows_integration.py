"""End-to-end tests of the real Windows keyboard pipeline.

These tests use the real WH_KEYBOARD_LL hook, the real controller and launcher,
and SendInput with scan codes only (the same path a physical keypad uses).
They are opt-in because they inject system-wide keyboard input and toggle
NumLock. Run them with ``scripts/run_integration.py``.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.skipif(sys.platform != "win32", reason="Windows keyboard pipeline tests"),
    pytest.mark.skipif(
        os.environ.get("KEYBORED_WINDOWS_INTEGRATION") != "1",
        reason="Set KEYBORED_WINDOWS_INTEGRATION=1 (or run scripts/run_integration.py)",
    ),
]

from keybored.config import SHORTCUT_KEYS, ConfigStore
from keybored.controller import AppController
from keybored.keyboard import VK_NUMLOCK

from tests.test_controller import FakeStartup

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t

VK_NUMPAD1 = 0x61
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
INPUT_KEYBOARD = 1
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
SW_SHOW = 5


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", INPUT_UNION)]


WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HANDLE),
    ]


user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = ctypes.c_uint
user32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
user32.MapVirtualKeyW.restype = ctypes.c_uint
user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint, ctypes.c_size_t]
user32.keybd_event.restype = None
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.DefWindowProcW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.WORD
user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
user32.UnregisterClassW.restype = wintypes.BOOL
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.SetFocus.argtypes = [wintypes.HWND]
user32.SetFocus.restype = wintypes.HWND
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def pump_messages() -> None:
    msg = wintypes.MSG()
    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def numlock_on() -> bool:
    pump_messages()
    time.sleep(0.02)
    pump_messages()
    return bool(user32.GetKeyState(VK_NUMLOCK) & 1)


def _toggle_numlock() -> None:
    scan = user32.MapVirtualKeyW(VK_NUMLOCK, 0)
    user32.keybd_event(VK_NUMLOCK, scan, 0, 0)
    time.sleep(0.06)
    user32.keybd_event(VK_NUMLOCK, scan, KEYEVENTF_KEYUP, 0)
    time.sleep(0.3)


def set_numlock(wanted: bool) -> None:
    for _ in range(3):
        if numlock_on() == wanted:
            return
        _toggle_numlock()
        time.sleep(0.1)
    if numlock_on() != wanted:
        raise RuntimeError(f"Could not turn NumLock {'on' if wanted else 'off'}")


@pytest.fixture
def restore_numlock():
    original = numlock_on()
    yield
    set_numlock(original)


def send_scancode(scan: int, *, up: bool = False) -> None:
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise OSError(f"SendInput failed: {ctypes.get_last_error()}")


def press_scancode(scan: int) -> None:
    send_scancode(scan)
    time.sleep(0.04)
    send_scancode(scan, up=True)
    time.sleep(0.08)


def press_vk_scancode(vk: int) -> None:
    press_scancode(user32.MapVirtualKeyW(vk, 0))


class KeyboardSink:
    """A focused Win32 window that records key messages it receives."""

    def __init__(self) -> None:
        self.keys: list[int] = []
        self.chars: list[str] = []
        self._wndproc = WNDPROC(self._handle_message)
        hinstance = kernel32.GetModuleHandleW(None)
        self._class_name = f"KeyBoredIntegrationSink_{os.getpid()}_{id(self)}"
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinstance
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))
        wc.hbrBackground = ctypes.c_void_p(6)
        wc.lpszClassName = self._class_name
        if not user32.RegisterClassExW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hinstance = hinstance
        self.hwnd = user32.CreateWindowExW(
            0,
            self._class_name,
            "KeyBored integration test sink",
            0x00CF0000 | 0x10000000,  # WS_OVERLAPPEDWINDOW | WS_VISIBLE
            80,
            80,
            320,
            180,
            None,
            None,
            hinstance,
            None,
        )
        if not self.hwnd:
            user32.UnregisterClassW(self._class_name, hinstance)
            raise ctypes.WinError(ctypes.get_last_error())

    def _handle_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_KEYDOWN:
            self.keys.append(int(wparam))
        elif msg == WM_CHAR:
            self.chars.append(chr(int(wparam)))
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def clear(self) -> None:
        self.keys.clear()
        self.chars.clear()

    def focus(self) -> None:
        current_tid = kernel32.GetCurrentThreadId()
        for _ in range(5):
            user32.ShowWindow(self.hwnd, SW_SHOW)
            user32.BringWindowToTop(self.hwnd)
            foreground = user32.GetForegroundWindow()
            foreground_tid = (
                user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
            )
            attached = False
            if foreground_tid and foreground_tid != current_tid:
                attached = bool(
                    user32.AttachThreadInput(current_tid, foreground_tid, True)
                )
            user32.SetForegroundWindow(self.hwnd)
            user32.SetFocus(self.hwnd)
            if attached:
                user32.AttachThreadInput(current_tid, foreground_tid, False)
            pump_messages()
            if user32.GetForegroundWindow() == self.hwnd:
                return
            time.sleep(0.05)
        raise AssertionError("Could not give the test window keyboard focus")

    def close(self) -> None:
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
        user32.UnregisterClassW(self._class_name, self.hinstance)


def make_fake_browser(tmp_path: Path, name: str, log_path: Path) -> Path:
    cmd = tmp_path / name
    cmd.write_text(f'@echo off\r\n>>"{log_path}" echo %*\r\n', encoding="utf-8")
    return cmd


def read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pump_messages()
        if predicate():
            return True
        time.sleep(0.02)
    pump_messages()
    return bool(predicate())


def write_config(tmp_path: Path, shortcuts: dict[int, dict]) -> Path:
    items = []
    for key in SHORTCUT_KEYS:
        item = {
            "key": key,
            "name": "",
            "url": "",
            "browser": "default",
            "browser_path": "",
            "enabled": False,
        }
        item.update(shortcuts.get(key, {}))
        items.append(item)
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"version": 2, "shortcuts": items}, indent=2), encoding="utf-8"
    )
    return path


def start_real_app(tmp_path: Path, shortcuts: dict[int, dict]):
    store = ConfigStore(write_config(tmp_path, shortcuts))
    store.load()
    controller = AppController(store, startup=FakeStartup())
    controller.start_services()
    assert controller.hook_running is True
    assert controller._hook.is_running is True
    return controller, store


def test_real_scancode_numpad_1_to_9_top_row_isolation_and_auto_repeat(
    tmp_path: Path, qapp, restore_numlock
) -> None:
    set_numlock(True)
    log_a = tmp_path / "a.log"
    log_b = tmp_path / "b.log"
    browser_a = make_fake_browser(tmp_path, "browser_a.cmd", log_a)
    browser_b = make_fake_browser(tmp_path, "browser_b.cmd", log_b)
    shortcuts = {}
    for index, key in enumerate(SHORTCUT_KEYS):
        browser = browser_a if index % 2 == 0 else browser_b
        shortcuts[key] = {
            "name": f"Site {key}",
            "url": f"https://example.com/numpad/{key}",
            "browser": "custom",
            "browser_path": str(browser),
            "enabled": True,
        }

    controller, store = start_real_app(tmp_path, shortcuts)
    sink = KeyboardSink()
    try:
        sink.focus()
        sink.clear()

        for key in SHORTCUT_KEYS:
            url = f"https://example.com/numpad/{key}"
            expected_log = log_a if shortcuts[key]["browser_path"] == str(browser_a) else log_b
            before = len(read_lines(expected_log))
            press_vk_scancode(VK_NUMPAD1 + key - 1)
            assert wait_until(lambda: len(read_lines(expected_log)) == before + 1), (
                f"Numpad {key} did not launch its browser"
            )
            assert url in read_lines(expected_log)
            assert sink.keys == [], f"Numpad {key} leaked into the foreground app: {sink.keys}"
            assert sink.chars == []

        assert sorted(read_lines(log_a)) == sorted(
            {
                f"https://example.com/numpad/{key}"
                for index, key in enumerate(SHORTCUT_KEYS)
                if index % 2 == 0
            }
        )
        assert sorted(read_lines(log_b)) == sorted(
            {
                f"https://example.com/numpad/{key}"
                for index, key in enumerate(SHORTCUT_KEYS)
                if index % 2 == 1
            }
        )

        # Holding a numpad key (auto-repeat) must not launch twice.
        count_before = len(read_lines(log_a))
        repeat_scan = user32.MapVirtualKeyW(VK_NUMPAD1 + 7 - 1, 0)
        send_scancode(repeat_scan)
        time.sleep(0.04)
        send_scancode(repeat_scan)
        time.sleep(0.04)
        send_scancode(repeat_scan, up=True)
        time.sleep(0.4)
        pump_messages()
        assert len(read_lines(log_a)) == count_before + 1
        assert sink.keys == []

        # Top-row digits must reach the foreground app and launch nothing.
        before_a = len(read_lines(log_a))
        before_b = len(read_lines(log_b))
        sink.clear()
        for digit in range(1, 10):
            press_vk_scancode(0x30 + digit)
        assert wait_until(lambda: len(sink.keys) >= 9)
        assert sink.keys[:9] == [0x30 + digit for digit in range(1, 10)]
        assert sink.chars[:9] == [str(digit) for digit in range(1, 10)]
        time.sleep(0.3)
        pump_messages()
        assert len(read_lines(log_a)) == before_a
        assert len(read_lines(log_b)) == before_b
    finally:
        controller.shutdown()
        assert controller._hook.is_running is False
        sink.close()


def test_real_numlock_off_keypad_passes_through_and_launches_nothing(
    tmp_path: Path, qapp, restore_numlock
) -> None:
    log = tmp_path / "numlock_off.log"
    browser = make_fake_browser(tmp_path, "browser_off.cmd", log)
    controller, _store = start_real_app(
        tmp_path,
        {
            1: {
                "name": "One",
                "url": "https://example.com/one",
                "browser": "custom",
                "browser_path": str(browser),
                "enabled": True,
            }
        },
    )
    sink = KeyboardSink()
    try:
        set_numlock(False)
        sink.focus()
        sink.clear()
        press_vk_scancode(VK_NUMPAD1)
        assert wait_until(lambda: len(sink.keys) >= 1), (
            "With NumLock off, the keypad key must reach the foreground app"
        )
        assert sink.keys[0] == 0x23  # VK_END, the normal NumLock-off function
        time.sleep(0.4)
        pump_messages()
        assert read_lines(log) == []

        # Turning NumLock back on makes the same physical key a shortcut again.
        set_numlock(True)
        sink.focus()
        sink.clear()
        press_vk_scancode(VK_NUMPAD1)
        assert wait_until(lambda: read_lines(log) == ["https://example.com/one"])
        assert sink.keys == []
    finally:
        controller.shutdown()
        sink.close()


def test_real_disabled_and_empty_keys_do_nothing_and_are_swallowed(
    tmp_path: Path, qapp, restore_numlock
) -> None:
    set_numlock(True)
    log = tmp_path / "states.log"
    browser = make_fake_browser(tmp_path, "browser_states.cmd", log)
    controller, _store = start_real_app(
        tmp_path,
        {
            1: {
                "name": "Enabled",
                "url": "https://example.com/enabled",
                "browser": "custom",
                "browser_path": str(browser),
                "enabled": True,
            },
            2: {
                "name": "Disabled",
                "url": "https://example.com/disabled",
                "browser": "custom",
                "browser_path": str(browser),
                "enabled": False,
            },
            # Key 3 stays empty.
        },
    )
    sink = KeyboardSink()
    try:
        sink.focus()
        sink.clear()

        for key in (2, 3):
            press_vk_scancode(VK_NUMPAD1 + key - 1)
        time.sleep(0.4)
        pump_messages()
        assert read_lines(log) == []
        assert sink.keys == []  # Disabled and empty keys are swallowed.

        press_vk_scancode(VK_NUMPAD1)
        assert wait_until(lambda: read_lines(log) == ["https://example.com/enabled"])
        assert sink.keys == []
    finally:
        controller.shutdown()
        sink.close()


def test_real_minimized_to_tray_pause_resume_and_shutdown(
    tmp_path: Path, qapp, restore_numlock
) -> None:
    from keybored.ui.main_window import MainWindow
    from keybored.ui.tray import TrayController

    set_numlock(True)
    log = tmp_path / "tray.log"
    browser = make_fake_browser(tmp_path, "browser_tray.cmd", log)
    controller, _store = start_real_app(
        tmp_path,
        {
            5: {
                "name": "Five",
                "url": "https://example.com/five",
                "browser": "custom",
                "browser_path": str(browser),
                "enabled": True,
            }
        },
    )
    window = MainWindow(controller)
    tray = TrayController(controller, window, qapp)
    tray.show()
    window.show()
    qapp.processEvents()
    sink = KeyboardSink()
    try:
        sink.focus()

        # Close the dashboard: it hides to the tray and the hook stays alive.
        window.close()
        qapp.processEvents()
        assert window.isVisible() is False
        assert controller.hook_running is True
        assert controller._hook.is_running is True
        press_vk_scancode(VK_NUMPAD1 + 5 - 1)
        assert wait_until(lambda: read_lines(log) == ["https://example.com/five"])

        # Pause releases the keypad: the key types normally and launches nothing.
        controller.set_paused(True)
        sink.focus()
        sink.clear()
        before = len(read_lines(log))
        press_vk_scancode(VK_NUMPAD1 + 5 - 1)
        assert wait_until(lambda: len(sink.keys) >= 1)
        assert sink.keys[0] == VK_NUMPAD1 + 5 - 1
        time.sleep(0.3)
        pump_messages()
        assert len(read_lines(log)) == before

        # Resume brings the shortcut back.
        controller.set_paused(False)
        sink.focus()
        sink.clear()
        press_vk_scancode(VK_NUMPAD1 + 5 - 1)
        assert wait_until(lambda: len(read_lines(log)) == before + 1)
        assert sink.keys == []

        # Shutdown removes the hook; later keys pass through and launch nothing.
        controller.shutdown()
        assert controller.hook_running is False
        assert controller._hook.is_running is False
        sink.focus()
        sink.clear()
        before = len(read_lines(log))
        press_vk_scancode(VK_NUMPAD1 + 5 - 1)
        assert wait_until(lambda: len(sink.keys) >= 1)
        time.sleep(0.3)
        pump_messages()
        assert len(read_lines(log)) == before
    finally:
        if controller.hook_running:
            controller.shutdown()
        tray.hide()
        window.prepare_exit()
        window.close()
        sink.close()
