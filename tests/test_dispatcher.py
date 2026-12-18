from __future__ import annotations

import time

import pytest

from keybored.browsers import BrowserNotFoundError
from keybored.config import Shortcut
from keybored.dispatcher import LaunchDispatcher


def wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_submit_before_start_is_rejected() -> None:
    dispatcher = LaunchDispatcher(lambda key: None, launcher=lambda *a: None)
    assert dispatcher.submit(5) is False
    assert dispatcher.is_running is False


def test_queue_dispatches_in_order_without_duplicates() -> None:
    shortcuts = {
        1: Shortcut(1, "One", "https://one.example", "chrome"),
        2: Shortcut(2, "Two", "https://two.example", "edge"),
    }
    calls: list[tuple[str, str, str]] = []
    successes: list[int] = []
    errors: list[tuple[int, str]] = []
    dispatcher = LaunchDispatcher(
        shortcuts.get,
        launcher=lambda url, browser, path: calls.append((url, browser, path)),
        on_success=successes.append,
        on_error=lambda key, message: errors.append((key, message)),
    )
    dispatcher.start()
    try:
        assert dispatcher.is_running
        for _ in range(10):
            assert dispatcher.submit(1) is True
        for _ in range(3):
            assert dispatcher.submit(2) is True
        assert wait_until(lambda: len(successes) == 13)
        time.sleep(0.1)
    finally:
        dispatcher.stop()

    assert len(calls) == 13
    assert calls[:10] == [("https://one.example", "chrome", "")] * 10
    assert calls[10:] == [("https://two.example", "edge", "")] * 3
    assert successes == [1] * 10 + [2] * 3
    assert errors == []
    assert dispatcher.is_running is False
    assert dispatcher.submit(1) is False


def test_disabled_empty_and_missing_shortcuts_are_ignored() -> None:
    shortcuts = {
        3: Shortcut(3, "Off", "https://off.example", "chrome", "", False),
        4: Shortcut(4, "", "", "chrome", "", False),
        5: Shortcut(5, "On", "https://on.example", "edge", "", True),
    }
    calls: list[tuple[str, str, str]] = []
    successes: list[int] = []
    errors: list[tuple[int, str]] = []
    dispatcher = LaunchDispatcher(
        shortcuts.get,
        launcher=lambda url, browser, path: calls.append((url, browser, path)),
        on_success=successes.append,
        on_error=lambda key, message: errors.append((key, message)),
    )
    dispatcher.start()
    try:
        for key in (2, 3, 4, 5):
            assert dispatcher.submit(key) is True
        assert wait_until(lambda: len(successes) == 1)
        time.sleep(0.08)
    finally:
        dispatcher.stop()

    assert calls == [("https://on.example", "edge", "")]
    assert successes == [5]
    assert errors == []


def test_launch_failures_are_reported_and_worker_keeps_running() -> None:
    shortcuts = {
        2: Shortcut(2, "Spotify", "https://open.spotify.com", "firefox"),
        4: Shortcut(4, "YouTube", "https://www.youtube.com", "chrome"),
    }
    calls: list[str] = []
    successes: list[int] = []
    errors: list[tuple[int, str]] = []

    def launcher(url: str, browser: str, path: str) -> None:
        calls.append(url)
        if browser == "firefox":
            raise BrowserNotFoundError(
                "Mozilla Firefox was not found on this PC. Open KeyBored and choose another browser for this key."
            )

    dispatcher = LaunchDispatcher(
        shortcuts.get,
        launcher=launcher,
        on_success=successes.append,
        on_error=lambda key, message: errors.append((key, message)),
    )
    dispatcher.start()
    try:
        dispatcher.submit(2)
        dispatcher.submit(4)
        assert wait_until(lambda: len(successes) == 1 and len(errors) == 1)
    finally:
        dispatcher.stop()

    assert calls == ["https://open.spotify.com", "https://www.youtube.com"]
    assert successes == [4]
    assert errors[0][0] == 2
    assert "Mozilla Firefox was not found" in errors[0][1]


def test_config_read_failure_is_reported() -> None:
    errors: list[tuple[int, str]] = []

    def broken_lookup(key: int) -> Shortcut:
        raise RuntimeError("disk unavailable")

    dispatcher = LaunchDispatcher(
        broken_lookup,
        launcher=lambda *a: None,
        on_error=lambda key, message: errors.append((key, message)),
    )
    dispatcher.start()
    try:
        dispatcher.submit(7)
        assert wait_until(lambda: len(errors) == 1)
    finally:
        dispatcher.stop()
    assert errors[0][0] == 7
    assert "could not read this shortcut" in errors[0][1]
    assert "disk unavailable" in errors[0][1]


def test_callback_errors_do_not_kill_the_worker() -> None:
    shortcut = Shortcut(5, "MrBeast", "https://www.youtube.com/@MrBeast", "edge")
    calls: list[str] = []

    def bad_success(key: int) -> None:
        raise RuntimeError("UI callback failed")

    dispatcher = LaunchDispatcher(
        {5: shortcut}.get,
        launcher=lambda url, browser, path: calls.append(url),
        on_success=bad_success,
    )
    dispatcher.start()
    try:
        dispatcher.submit(5)
        dispatcher.submit(5)
        assert wait_until(lambda: len(calls) == 2)
    finally:
        dispatcher.stop()
    assert calls == ["https://www.youtube.com/@MrBeast"] * 2
