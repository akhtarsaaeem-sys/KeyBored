from __future__ import annotations

import ctypes
import os
import sys
import threading
import time

import pytest

from keybored.keyboard import (
    NUMPAD_VK_CODES,
    ShortcutGate,
    VK_NUMLOCK,
    VK_NUMPAD1,
    VK_NUMPAD5,
    VK_NUMPAD9,
    VK_NUMPAD0,
    KeyboardHook,
)


def make_gate(active=range(1, 10)) -> tuple[ShortcutGate, list[int]]:
    triggered: list[int] = []
    return ShortcutGate(triggered.append, active), triggered


def test_virtual_key_constants_distinguish_numpad_from_top_row() -> None:
    top_row = set(range(0x31, 0x3A))  # '1' through '9'
    assert set(NUMPAD_VK_CODES) == set(range(0x61, 0x6A))
    assert set(NUMPAD_VK_CODES).isdisjoint(top_row)
    assert VK_NUMPAD1 == 0x61 and VK_NUMPAD5 == 0x65 and VK_NUMPAD9 == 0x69
    assert VK_NUMPAD0 == 0x60 and VK_NUMLOCK == 0x90


def test_all_nine_numpad_keys_trigger_once_with_numlock_on() -> None:
    gate, triggered = make_gate()
    for key in range(1, 10):
        vk = VK_NUMPAD1 + key - 1
        assert gate.handle(vk, True, True) is True
        assert triggered == list(range(1, key + 1))
        # Holding the key repeats key-down, but must not launch again.
        assert gate.handle(vk, True, True) is True
        assert triggered == list(range(1, key + 1))
        # Key-up belongs to the captured key and must not leak to the app.
        assert gate.handle(vk, False, True) is True
    assert triggered == list(range(1, 10))


def test_top_row_numbers_never_trigger_or_get_swallowed() -> None:
    gate, triggered = make_gate()
    for vk in range(0x31, 0x3A):
        assert gate.handle(vk, True, True) is False
        assert gate.handle(vk, True, False) is False
        assert gate.handle(vk, False, True) is False
    assert triggered == []


def test_numlock_off_disables_all_nine_keys() -> None:
    gate, triggered = make_gate()
    for key in range(1, 10):
        vk = VK_NUMPAD1 + key - 1
        assert gate.handle(vk, True, False) is False
        assert gate.handle(vk, False, False) is False
    assert triggered == []


def test_disabled_or_unassigned_keys_are_swallowed_and_do_nothing() -> None:
    gate, triggered = make_gate(active={1, 5})
    # Keys 2, 4 and 9 are captured (NumLock on) but inactive: nothing launches,
    # and the key-down/key-up do not leak to the foreground app.
    for vk in (VK_NUMPAD1 + 1, VK_NUMPAD1 + 3, VK_NUMPAD1 + 8):
        assert gate.handle(vk, True, True) is True
        assert gate.handle(vk, True, True) is True  # auto-repeat
        assert gate.handle(vk, False, True) is True
    assert triggered == []

    assert gate.handle(VK_NUMPAD1, True, True) is True
    assert gate.handle(VK_NUMPAD1, False, True) is True
    assert gate.handle(VK_NUMPAD5, True, True) is True
    assert gate.handle(VK_NUMPAD5, False, True) is True
    assert triggered == [1, 5]


def test_pause_releases_all_keys_to_type_normally() -> None:
    gate, triggered = make_gate()
    gate.set_active_keys(set())
    gate.set_captured_keys(set())
    for key in range(1, 10):
        vk = VK_NUMPAD1 + key - 1
        assert gate.handle(vk, True, True) is False
        assert gate.handle(vk, False, True) is False
    assert triggered == []

    gate.set_active_keys({9})
    gate.set_captured_keys({9})
    assert gate.handle(VK_NUMPAD9, True, True) is True
    assert gate.handle(VK_NUMPAD9, False, True) is True
    assert triggered == [9]
    # A non-captured key passes through when only key 9 is captured.
    assert gate.handle(VK_NUMPAD1, True, True) is False


def test_disabling_a_key_while_held_never_triggers_twice_or_leaks_input() -> None:
    gate, triggered = make_gate(active={5})
    assert gate.handle(VK_NUMPAD5, True, True) is True
    assert gate.handle(VK_NUMPAD5, True, True) is True  # repeat swallowed
    assert triggered == [5]

    # The key is disabled while held, but it is still captured, so its repeat
    # and key-up stay swallowed and no second launch occurs.
    gate.set_active_keys(set())
    assert gate.handle(VK_NUMPAD5, True, True) is True
    assert gate.handle(VK_NUMPAD5, False, True) is True
    assert triggered == [5]

    gate.set_active_keys({5})
    assert gate.handle(VK_NUMPAD5, True, True) is True
    assert gate.handle(VK_NUMPAD5, False, True) is True
    assert triggered == [5, 5]


def test_pausing_while_key_is_held_releases_it() -> None:
    gate, triggered = make_gate(active={5})
    assert gate.handle(VK_NUMPAD5, True, True) is True
    gate.set_active_keys(set())
    gate.set_captured_keys(set())
    assert gate.handle(VK_NUMPAD5, False, True) is False
    assert gate.handle(VK_NUMPAD5, True, True) is False
    assert triggered == [5]


def test_numlock_event_resets_held_keys() -> None:
    gate, triggered = make_gate(active={5})
    assert gate.handle(VK_NUMPAD5, True, True) is True
    assert gate.handle(VK_NUM_LOCK_EVENT(), True, True) is False
    assert gate.handle(VK_NUMPAD5, True, True) is True
    assert triggered == [5, 5]


def VK_NUM_LOCK_EVENT() -> int:
    return VK_NUMLOCK


def test_flaky_callback_does_not_escape_the_gate() -> None:
    def bad_callback(key: int) -> None:
        raise RuntimeError("callback failed")

    gate = ShortcutGate(bad_callback, {5})
    assert gate.handle(VK_NUMPAD5, True, True) is True  # Still swallows the key.
    assert gate.handle(VK_NUMPAD5, False, True) is True


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keyboard hook only")
def test_windows_hook_installs_stops_and_restarts() -> None:
    hook = KeyboardHook(lambda key: None, active_keys={1, 2, 3, 4, 5, 6, 7, 8, 9})
    hook.start()
    try:
        assert hook.is_running
    finally:
        hook.stop()
    assert not hook.is_running

    hook.start()
    try:
        assert hook.is_running
    finally:
        hook.stop()
    assert not hook.is_running


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keyboard hook only")
@pytest.mark.skipif(
    not os.environ.get("KEYBORED_HOOK_INTEGRATION"),
    reason="Set KEYBORED_HOOK_INTEGRATION=1 to inject a real numpad key",
)
def test_real_hook_captures_numpad5_and_suppresses_auto_repeat() -> None:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    # Read NumLock after pumping the message queue so the state is current.
    from ctypes import wintypes

    msg = wintypes.MSG()
    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        user32.DispatchMessageW(ctypes.byref(msg))
    if not (user32.GetKeyState(VK_NUMLOCK) & 1):
        pytest.skip("NumLock is off; turn it on to run the real keyboard injection test")

    user32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
    user32.MapVirtualKeyW.restype = ctypes.c_uint
    user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint, ctypes.c_size_t]
    user32.keybd_event.restype = None

    triggered: list[int] = []
    first = threading.Event()
    second = threading.Event()

    def on_shortcut(key: int) -> None:
        triggered.append(key)
        if len(triggered) == 1:
            first.set()
        elif len(triggered) == 2:
            second.set()

    hook = KeyboardHook(on_shortcut, active_keys=set(range(1, 10)))
    hook.start()
    try:
        scan = user32.MapVirtualKeyW(VK_NUMPAD5, 0)
        user32.keybd_event(VK_NUMPAD5, scan, 0, 0)
        time.sleep(0.04)
        user32.keybd_event(VK_NUMPAD5, scan, 2, 0)  # KEYEVENTF_KEYUP
        assert first.wait(1.0), "The hook did not see the injected numpad 5 key"
        settle_until = time.monotonic() + 0.15
        while time.monotonic() < settle_until:
            time.sleep(0.01)
        assert triggered == [5]

        # Two key-downs without a key-up: only the first one should launch.
        user32.keybd_event(VK_NUMPAD5, scan, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(VK_NUMPAD5, scan, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(VK_NUMPAD5, scan, 2, 0)
        assert second.wait(1.0)
        time.sleep(0.15)
        assert triggered == [5, 5]
    finally:
        hook.stop()
