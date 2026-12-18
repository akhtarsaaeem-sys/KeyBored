"""Application controller: connects configuration, hook, launcher, and startup."""

from __future__ import annotations

import logging
import threading
from typing import Callable, Iterable

from PySide6.QtCore import QObject, Signal

from .browsers import (
    BrowserInfo,
    browser_label,
    detect_browsers,
    launch_url,
)
from .config import (
    BROWSER_IDS,
    ConfigError,
    ConfigStore,
    SHORTCUT_KEYS,
    Shortcut,
    ValidationError,
    normalize_url,
)
from .dispatcher import LaunchDispatcher
from .keyboard import HookError, KeyboardHook
from .logging_setup import configure_logging
from .startup import StartupError, StartupManager

log = logging.getLogger(__name__)


class AppController(QObject):
    state_changed = Signal()
    shortcut_launched = Signal(int)
    shortcut_failed = Signal(int, str)
    test_finished = Signal(int, bool, str)
    error_occurred = Signal(str, str)

    def __init__(
        self,
        store: ConfigStore,
        *,
        startup: StartupManager | None = None,
        hook: KeyboardHook | None = None,
        dispatcher: LaunchDispatcher | None = None,
        launcher: Callable[[str, str, str], object] = launch_url,
        browser_detector: Callable[[], Iterable[BrowserInfo]] = detect_browsers,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self._startup = startup or StartupManager()
        self._hook = hook or KeyboardHook(
            on_shortcut=self._on_hook_key, active_keys=store.active_keys()
        )
        self._dispatcher = dispatcher or LaunchDispatcher(
            get_shortcut=self._shortcut_for_launch,
            launcher=launcher,
            on_error=self._on_launch_error,
            on_success=self._on_launch_success,
        )
        self._launcher = launcher
        self._browser_detector = browser_detector
        self._browsers: list[BrowserInfo] = list(browser_detector())
        self._paused = False
        self._hook_running = False
        self._shut_down = False
        self._startup_enabled = False
        self.startup_error: str | None = None
        self.hook_error: str | None = None

    # ------------------------------------------------------------------ state
    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def hook_running(self) -> bool:
        return self._hook_running

    @property
    def startup_enabled(self) -> bool:
        return self._startup_enabled

    @property
    def browsers(self) -> list[BrowserInfo]:
        return list(self._browsers)

    def refresh_browsers(self) -> list[BrowserInfo]:
        self._browsers = list(self._browser_detector())
        return list(self._browsers)

    def shortcut(self, key: int) -> Shortcut | None:
        return self.store.get(key)

    # --------------------------------------------------------------- lifecycle
    def start_services(self) -> None:
        """Read startup state, start the launcher, then install the keyboard hook."""
        log.info("Starting KeyBored services")
        try:
            self._startup_enabled = self._startup.is_enabled()
        except StartupError as exc:
            self._startup_enabled = False
            self.startup_error = str(exc)
            log.warning("Startup state could not be read: %s", exc)

        self._dispatcher.start()
        try:
            self._hook.start()
        except HookError as exc:
            self._hook_running = False
            self.hook_error = str(exc)
            log.error("Keyboard hook failed: %s", exc)
            self.error_occurred.emit("Keyboard shortcuts are not running", str(exc))
        else:
            self._hook_running = True
            self.hook_error = None
        self._apply_active_keys()
        log.info(
            "Keyboard shortcuts ready: active keys=%s, paused=%s",
            sorted(self.store.active_keys()),
            self._paused,
        )
        self.state_changed.emit()

    def shutdown(self) -> None:
        """Unregister the hook and stop the launcher. Safe to call twice."""
        if self._shut_down:
            return
        self._shut_down = True
        self._paused = True
        log.info("Shutting down KeyBored services")
        try:
            self._hook.set_active_keys(set())
            self._hook.set_captured_keys(set())
        except Exception:
            log.exception("Could not clear hook keys during shutdown")
        try:
            self._hook.stop()
        except HookError as exc:
            log.error("Keyboard hook shutdown problem: %s", exc)
        self._hook_running = False
        self._dispatcher.stop()

    # ------------------------------------------------------------------ actions
    def set_paused(self, paused: bool) -> None:
        paused = bool(paused)
        if self._paused == paused or self._shut_down:
            return
        self._paused = paused
        log.info("Shortcuts %s", "paused" if paused else "resumed")
        self._apply_active_keys()
        self.state_changed.emit()

    def toggle_paused(self) -> None:
        self.set_paused(not self._paused)

    def save_shortcut(
        self,
        key: int,
        name: str,
        url: str,
        browser: str,
        browser_path: str,
        enabled: bool,
    ) -> Shortcut:
        saved = self.store.update_shortcut(
            key=key,
            name=name,
            url=url,
            browser=browser,
            browser_path=browser_path,
            enabled=enabled,
        )
        log.info(
            "Saved Numpad %s shortcut: name=%r url=%r browser=%s enabled=%s assigned=%s",
            key,
            saved.name,
            saved.url,
            saved.browser,
            saved.enabled,
            saved.assigned,
        )
        self._apply_active_keys()
        self.state_changed.emit()
        return saved

    def test_shortcut(self, key: int, url: str, browser: str, browser_path: str) -> str:
        """Open a URL once with the selected browser. This does not change settings."""
        opened_url = normalize_url(url)
        if browser not in BROWSER_IDS:
            browser = "default"
        if browser != "custom":
            browser_path = ""
        log.info(
            "Test link for Numpad %s: url=%r browser=%s", key, opened_url, browser
        )

        def worker() -> None:
            try:
                self._launcher(opened_url, browser, browser_path)
            except Exception as exc:
                message = str(exc).strip() or "The selected browser could not be opened."
                log.warning("Test launch failed: %s", message)
                self._emit_test(key, False, message)
                return
            label = browser_label(browser, browser_path)
            self._emit_test(key, True, f"Test link opened in {label}.")

        threading.Thread(target=worker, name="KeyBoredTestLaunch", daemon=True).start()
        return opened_url

    def _emit_test(self, key: int, ok: bool, message: str) -> None:
        try:
            self.test_finished.emit(key, ok, message)
        except RuntimeError:
            pass  # The window closed before the test finished.

    def set_startup(self, enabled: bool) -> tuple[bool, str]:
        try:
            self._startup.set_enabled(bool(enabled))
            actual = self._startup.is_enabled()
            if actual != bool(enabled):
                raise StartupError(
                    "Windows did not keep the Start with Windows setting."
                )
        except StartupError as exc:
            log.warning("Startup setting failed: %s", exc)
            self.startup_error = str(exc)
            try:
                self._startup_enabled = self._startup.is_enabled()
            except StartupError:
                self._startup_enabled = False
            self.state_changed.emit()
            return False, str(exc)

        self.startup_error = None
        self._startup_enabled = actual
        self.state_changed.emit()
        if actual:
            return True, "Start with Windows is on. KeyBored will open in the tray when you sign in."
        return True, "Start with Windows is off."

    # -------------------------------------------------------------- hook helpers
    def _on_hook_key(self, key: int) -> None:
        # Runs on the hook thread. Only enqueue; never open a browser here.
        if self._paused or self._shut_down:
            log.info("Numpad %s ignored because shortcuts are paused", key)
            return
        queued = self._dispatcher.submit(key)
        if queued:
            log.info("Numpad %s request queued for launch", key)
        else:
            log.warning("Numpad %s request could not be queued", key)

    def _shortcut_for_launch(self, key: int) -> Shortcut | None:
        if self._paused or self._shut_down:
            log.info("Numpad %s launch skipped because shortcuts are paused", key)
            return None
        shortcut = self.store.get(key)
        log.info(
            "Shortcut lookup for Numpad %s: %s",
            key,
            "missing"
            if shortcut is None
            else f"name={shortcut.name!r} enabled={shortcut.enabled} url={shortcut.url!r} browser={shortcut.browser}",
        )
        return shortcut

    def _apply_active_keys(self) -> None:
        if self._paused or self._shut_down:
            # Paused or exiting: release the whole keypad so it types normally.
            self._hook.set_active_keys(set())
            self._hook.set_captured_keys(set())
            return
        self._hook.set_active_keys(self.store.active_keys())
        # While active, every numpad key is captured. Disabled or unassigned
        # ones are swallowed and do nothing; assigned ones launch their site.
        self._hook.set_captured_keys(set(SHORTCUT_KEYS))

    def _on_launch_success(self, key: int) -> None:
        log.info("Numpad %s shortcut launched", key)
        try:
            self.shortcut_launched.emit(key)
        except RuntimeError:
            pass

    def _on_launch_error(self, key: int, message: str) -> None:
        try:
            self.shortcut_failed.emit(key, message)
        except RuntimeError:
            pass
