from __future__ import annotations

import time
from pathlib import Path

import pytest

from keybored.browsers import BrowserInfo, BrowserNotFoundError, DEFAULT_BROWSER
from keybored.config import ConfigStore, SHORTCUT_KEYS, ValidationError
from keybored.controller import AppController
from keybored.keyboard import HookError
from keybored.startup import StartupError


class FakeHook:
    def __init__(self, active_keys=()) -> None:
        self.active_keys = set(active_keys)
        self.captured_keys: set[int] = set()
        self.on_shortcut = lambda key: None
        self.started = False
        self.stop_calls = 0
        self.fail: str | None = None

    @property
    def is_running(self) -> bool:
        return self.started

    def start(self) -> None:
        if self.fail:
            raise HookError(self.fail)
        self.started = True

    def stop(self) -> None:
        self.started = False
        self.stop_calls += 1

    def set_active_keys(self, keys) -> None:
        self.active_keys = set(keys)

    def set_captured_keys(self, keys) -> None:
        self.captured_keys = set(keys)


class FakeDispatcher:
    def __init__(self) -> None:
        self.submitted: list[int] = []
        self.started = False
        self.stop_calls = 0
        self.accepting = False

    def start(self) -> None:
        self.started = True
        self.accepting = True

    def submit(self, key: int) -> bool:
        if not self.accepting:
            return False
        self.submitted.append(key)
        return True

    def stop(self) -> None:
        self.accepting = False
        self.stop_calls += 1


class FakeStartup:
    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled
        self.fail: str | None = None

    def is_enabled(self) -> bool:
        return self.enabled

    def set_enabled(self, enabled: bool) -> None:
        if self.fail:
            raise StartupError(self.fail)
        self.enabled = bool(enabled)


def wait_until(predicate, qapp, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return bool(predicate())


def make_controller(
    tmp_path: Path,
    qapp,
    *,
    startup: FakeStartup | None = None,
    hook_fail: str | None = None,
    launcher=None,
    browsers: list[BrowserInfo] | None = None,
):
    store = ConfigStore(tmp_path / "config.json")
    store.load()
    hook = FakeHook(store.active_keys())
    hook.fail = hook_fail
    dispatcher = FakeDispatcher()
    launched: list[tuple[str, str, str]] = []

    def default_launcher(url: str, browser: str, browser_path: str) -> None:
        launched.append((url, browser, browser_path))

    controller = AppController(
        store,
        startup=startup or FakeStartup(),
        hook=hook,
        dispatcher=dispatcher,
        launcher=launcher or default_launcher,
        browser_detector=lambda: browsers or [DEFAULT_BROWSER],
    )
    hook.on_shortcut = controller._on_hook_key
    return controller, store, hook, dispatcher, launched


def test_start_pause_resume_and_shutdown_lifecycle(tmp_path: Path, qapp) -> None:
    controller, store, hook, dispatcher, _launched = make_controller(tmp_path, qapp)
    store.update_shortcut(5, "Site Five", "https://five.example", "default", "", True)
    store.update_shortcut(4, "Site Four", "https://four.example", "default", "", True)
    hook.active_keys = store.active_keys()
    states: list[bool] = []
    controller.state_changed.connect(lambda: states.append(controller.paused))

    controller.start_services()
    assert hook.started and dispatcher.started
    assert controller.hook_running is True
    assert controller.paused is False
    assert hook.active_keys == {4, 5}
    assert hook.captured_keys == set(SHORTCUT_KEYS)
    assert states == [False]

    hook.on_shortcut(5)
    assert dispatcher.submitted == [5]

    controller.set_paused(True)
    assert controller.paused is True
    assert hook.active_keys == set()
    assert hook.captured_keys == set()  # Paused: the keypad types normally.
    hook.on_shortcut(5)  # Even a late callback must not queue work while paused.
    assert dispatcher.submitted == [5]
    assert states[-1] is True

    controller.toggle_paused()
    assert controller.paused is False
    assert hook.active_keys == {4, 5}
    assert hook.captured_keys == set(SHORTCUT_KEYS)
    hook.on_shortcut(4)
    assert dispatcher.submitted == [5, 4]

    controller.shutdown()
    assert hook.stop_calls == 1
    assert hook.active_keys == set()
    assert hook.captured_keys == set()
    assert dispatcher.stop_calls == 1
    assert controller.hook_running is False
    controller.shutdown()
    assert hook.stop_calls == 1 and dispatcher.stop_calls == 1


def test_saving_updates_hook_keys_and_persists_per_key_browsers(tmp_path: Path, qapp) -> None:
    controller, store, hook, _dispatcher, _launched = make_controller(tmp_path, qapp)
    controller.start_services()
    try:
        saved4 = controller.save_shortcut(
            4, "YouTube", "https://www.youtube.com/feed/subscriptions", "chrome", "", True
        )
        saved5 = controller.save_shortcut(
            5, "MrBeast", "https://www.youtube.com/@MrBeast", "edge", "", True
        )
        assert saved4.browser == "chrome" and saved5.browser == "edge"
        assert hook.active_keys == {4, 5}

        controller.save_shortcut(6, "Netflix", "https://www.netflix.com", "firefox", "", False)
        assert 6 not in hook.active_keys
        assert 6 in hook.captured_keys  # Disabled keys are still swallowed and do nothing.
        controller.save_shortcut(2, "", "", "default", "", False)
        assert 2 not in hook.active_keys
        assert 2 in hook.captured_keys
        assert hook.captured_keys == set(SHORTCUT_KEYS)

        with pytest.raises(ValidationError, match="Numpad 4"):
            controller.save_shortcut(5, "YouTube copy", "https://www.youtube.com/feed/subscriptions", "chrome", "", True)
        assert store.get(4).name == "YouTube"
        assert store.get(4).url == "https://www.youtube.com/feed/subscriptions"
    finally:
        controller.shutdown()

    reloaded = ConfigStore(store.path)
    reloaded.load()
    assert reloaded.get(4).browser == "chrome"
    assert reloaded.get(5).browser == "edge"
    assert reloaded.get(6).enabled is False
    assert reloaded.get(2).assigned is False


def test_hook_start_failure_is_reported_but_app_stays_usable(tmp_path: Path, qapp) -> None:
    controller, _store, hook, dispatcher, _launched = make_controller(
        tmp_path, qapp, hook_fail="Windows blocked the hook."
    )
    errors: list[tuple[str, str]] = []
    controller.error_occurred.connect(lambda title, message: errors.append((title, message)))

    controller.start_services()
    assert controller.hook_running is False
    assert controller.hook_error == "Windows blocked the hook."
    assert dispatcher.started is True
    assert errors == [("Keyboard shortcuts are not running", "Windows blocked the hook.")]

    # Saving still works even when keyboard detection is unavailable.
    saved = controller.save_shortcut(9, "GitHub", "https://github.com/notifications", "chrome", "", True)
    assert saved.url == "https://github.com/notifications"
    assert hook.active_keys == {9}
    assert hook.captured_keys == set(SHORTCUT_KEYS)
    controller.shutdown()
    assert dispatcher.stop_calls == 1


def test_failing_keyboard_hook_emits_error_only_from_start(tmp_path: Path, qapp) -> None:
    controller, _store, _hook, _dispatcher, _launched = make_controller(tmp_path, qapp)
    errors: list[str] = []
    controller.error_occurred.connect(lambda _title, message: errors.append(message))
    controller.start_services()
    assert errors == []
    controller.shutdown()


def test_startup_toggle_success_failure_and_restore(tmp_path: Path, qapp) -> None:
    startup = FakeStartup(enabled=True)
    controller, _store, _hook, _dispatcher, _launched = make_controller(
        tmp_path, qapp, startup=startup
    )
    controller.start_services()
    assert controller.startup_enabled is True

    ok, message = controller.set_startup(False)
    assert ok is True and startup.enabled is False
    assert controller.startup_enabled is False
    assert "off" in message

    ok, message = controller.set_startup(True)
    assert ok is True and startup.enabled is True
    assert controller.startup_enabled is True
    assert "tray" in message

    startup.fail = "Access is denied."
    ok, message = controller.set_startup(False)
    assert ok is False
    assert "Access is denied" in message
    assert controller.startup_enabled is True  # Re-read actual state and keep it.
    assert controller.startup_error and "Access is denied" in controller.startup_error

    startup.fail = None
    ok, message = controller.set_startup(False)
    assert ok is True and controller.startup_enabled is False
    assert controller.startup_error is None
    controller.shutdown()


def test_startup_read_failure_does_not_block_start(tmp_path: Path, qapp) -> None:
    startup = FakeStartup(enabled=True)

    def fail_read() -> bool:
        raise StartupError("Registry is unavailable.")

    startup.is_enabled = fail_read  # type: ignore[method-assign]
    controller, _store, _hook, _dispatcher, _launched = make_controller(
        tmp_path, qapp, startup=startup
    )
    controller.start_services()
    assert controller.startup_enabled is False
    assert controller.startup_error == "Registry is unavailable."
    assert controller.hook_running is True
    controller.shutdown()


def test_test_shortcut_launches_in_background_without_saving(tmp_path: Path, qapp) -> None:
    launches: list[tuple[str, str, str]] = []

    def launcher(url: str, browser: str, browser_path: str) -> None:
        launches.append((url, browser, browser_path))

    controller, store, _hook, _dispatcher, _launched = make_controller(
        tmp_path, qapp, launcher=launcher
    )
    finished: list[tuple[int, bool, str]] = []
    controller.test_finished.connect(lambda key, ok, message: finished.append((key, ok, message)))

    opened = controller.test_shortcut(4, "example.com/test?x=1#part", "custom", r"C:\b\b.exe")
    assert opened == "https://example.com/test?x=1#part"
    assert wait_until(lambda: len(launches) == 1, qapp)
    assert launches == [("https://example.com/test?x=1#part", "custom", r"C:\b\b.exe")]
    assert wait_until(lambda: len(finished) == 1, qapp)
    assert finished[0][0] == 4 and finished[0][1] is True
    assert "Test link opened" in finished[0][2]

    # A known browser receives no stray custom path, and nothing is saved.
    launches.clear()
    finished.clear()
    controller.test_shortcut(7, "https://example.com", "chrome", r"C:\ignored.exe")
    assert wait_until(lambda: len(finished) == 1, qapp)
    assert launches == [("https://example.com", "chrome", "")]
    assert store.get(7).assigned is False

    with pytest.raises(ValidationError):
        controller.test_shortcut(7, "javascript:alert(1)", "default", "")
    controller.shutdown()


def test_test_shortcut_reports_browser_errors(tmp_path: Path, qapp) -> None:
    def failing_launcher(url: str, browser: str, browser_path: str) -> None:
        raise BrowserNotFoundError(
            "Mozilla Firefox was not found on this PC. Open KeyBored and choose another browser for this key."
        )

    controller, _store, _hook, _dispatcher, _launched = make_controller(
        tmp_path, qapp, launcher=failing_launcher
    )
    finished: list[tuple[int, bool, str]] = []
    controller.test_finished.connect(lambda key, ok, message: finished.append((key, ok, message)))
    controller.test_shortcut(3, "https://mail.google.com", "firefox", "")
    assert wait_until(lambda: len(finished) == 1, qapp)
    key, ok, message = finished[0]
    assert key == 3 and ok is False
    assert "Mozilla Firefox was not found" in message
    controller.shutdown()


def test_browser_list_can_be_refreshed(tmp_path: Path, qapp) -> None:
    detector_calls: list[int] = []
    store = ConfigStore(tmp_path / "config.json")
    store.load()
    browsers = [DEFAULT_BROWSER]

    def detector() -> list[BrowserInfo]:
        detector_calls.append(1)
        return list(browsers)

    controller = AppController(
        store,
        startup=FakeStartup(),
        hook=FakeHook(),
        dispatcher=FakeDispatcher(),
        launcher=lambda *a: None,
        browser_detector=detector,
    )
    assert len(controller.browsers) == 1
    browsers.append(BrowserInfo("edge", "Microsoft Edge", r"C:\Edge\msedge.exe"))
    refreshed = controller.refresh_browsers()
    assert [info.id for info in refreshed] == ["default", "edge"]
    assert len(controller.browsers) == 2
    assert len(detector_calls) == 2
    controller.shutdown()
