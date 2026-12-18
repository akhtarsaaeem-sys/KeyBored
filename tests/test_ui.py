from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog

from keybored.browsers import BrowserInfo, BrowserNotFoundError, DEFAULT_BROWSER
from keybored.config import ConfigStore
from keybored.controller import AppController
from keybored.ui.main_window import MainWindow

from tests.test_controller import FakeDispatcher, FakeHook, FakeStartup, wait_until


def make_window(
    tmp_path: Path,
    qapp,
    *,
    browsers: list[BrowserInfo] | None = None,
    launcher=None,
    startup: FakeStartup | None = None,
    configure=None,
):
    store = ConfigStore(tmp_path / "config.json")
    store.load()
    if configure is not None:
        configure(store)
    available = browsers or [
        DEFAULT_BROWSER,
        BrowserInfo("chrome", "Google Chrome", str(tmp_path / "chrome.exe")),
        BrowserInfo("edge", "Microsoft Edge", str(tmp_path / "msedge.exe")),
        BrowserInfo("firefox", "Mozilla Firefox", str(tmp_path / "firefox.exe")),
    ]
    hook = FakeHook(store.active_keys())
    dispatcher = FakeDispatcher()
    launches: list[tuple[str, str, str]] = []

    def default_launcher(url: str, browser: str, browser_path: str) -> None:
        launches.append((url, browser, browser_path))

    controller = AppController(
        store,
        startup=startup or FakeStartup(),
        hook=hook,
        dispatcher=dispatcher,
        launcher=launcher or default_launcher,
        browser_detector=lambda: list(available),
    )
    window = MainWindow(controller)
    window.show()
    qapp.processEvents()
    return controller, window, store, hook, launches


def banner_text(window: MainWindow) -> str:
    return window._panel._banner._label.text()


def test_dashboard_starts_empty_and_shows_placeholders(tmp_path: Path, qapp) -> None:
    controller, window, store, hook, _launches = make_window(tmp_path, qapp)
    controller.start_services()
    qapp.processEvents()
    try:
        assert set(window._cards) == set(range(1, 10))
        for key in (7, 8, 9, 4, 5, 6, 1, 2, 3):
            card = window._cards[key]
            assert card._name.fullText() == "Not assigned"
            assert card._browser.fullText() == "Not set"
            assert card._badge.text() == "–"
            assert card._state.isVisible() is False
        assert store.active_keys() == set()
        assert window._cards[7].isChecked()
        assert window._panel.current_key == 7
        assert window._panel.name_edit.text() == ""
        assert window._panel.url_edit.text() == ""
        assert window._panel.enable_switch.isChecked() is True
        assert window._panel._status.text() == "Unassigned"
        assert "Shortcuts active" == window._status_text.text()
        assert "0 of 9 shortcuts active" == window._summary_label.text()
        assert window._pause_button.isEnabled() is True

        # Clicking another key loads that empty key into the editor.
        window._cards[5].click()
        qapp.processEvents()
        assert window._cards[5].isChecked()
        assert window._panel.current_key == 5
        assert window._panel.name_edit.text() == ""
        assert window._panel.url_edit.text() == ""
        assert window._panel.enable_switch.isChecked() is True
        assert window._panel.browser_combo.currentData() == "default"

        # Pause and resume update the chip, button, and hook.
        window._pause_button.click()
        qapp.processEvents()
        assert hook.active_keys == set()
        assert hook.captured_keys == set()
        assert window._status_text.text() == "Shortcuts paused"
        assert window._pause_button.text() == "Resume"
        window._pause_button.click()
        qapp.processEvents()
        assert hook.active_keys == set()
        assert hook.captured_keys == set(range(1, 10))
        assert window._pause_button.text() == "Pause"
    finally:
        controller.shutdown()
        window.close()


def test_editor_saves_independent_browsers_urls_and_toggle(tmp_path: Path, qapp) -> None:
    controller, window, store, hook, _launches = make_window(tmp_path, qapp)
    controller.start_services()
    panel = window._panel
    qapp.processEvents()
    try:
        # Filling in an empty key and saving makes it active right away.
        for key, browser, name, url in (
            (4, "chrome", "YouTube Subs", "youtube.com/feed/subscriptions?persist=1#top"),
            (5, "edge", "MrBeast Videos", "https://www.youtube.com/@MrBeast/videos"),
        ):
            window._cards[key].click()
            qapp.processEvents()
            assert panel.enable_switch.isChecked() is True
            panel.name_edit.setText(name)
            panel.url_edit.setText(url)
            panel.browser_combo.setCurrentIndex(panel.browser_combo.findData(browser))
            panel.save_button.click()
            qapp.processEvents()

        assert store.get(4).browser == "chrome"
        assert store.get(4).enabled is True
        assert store.get(4).url == "https://youtube.com/feed/subscriptions?persist=1#top"
        assert store.get(5).browser == "edge"
        assert hook.active_keys == {4, 5}
        assert window._cards[4]._browser.fullText() == "Chrome"
        assert window._cards[5]._browser.fullText() == "Edge"
        assert window._cards[5]._name.fullText() == "MrBeast Videos"
        assert "Saved" in banner_text(window)
        assert "2 of 9 shortcuts active" == window._summary_label.text()

        # A new shortcut saved with Enable off stays inactive and shows OFF.
        window._cards[6].click()
        qapp.processEvents()
        panel.name_edit.setText("Netflix")
        panel.url_edit.setText("https://www.netflix.com")
        panel.browser_combo.setCurrentIndex(panel.browser_combo.findData("firefox"))
        panel.enable_switch.click()
        panel.save_button.click()
        qapp.processEvents()
        assert store.get(6).enabled is False
        assert 6 not in hook.active_keys
        assert 6 in hook.captured_keys  # Off means no action, not pass-through typing.
        assert window._cards[6]._state.text() == "OFF"
        assert "2 of 9 shortcuts active" == window._summary_label.text()

        # Disable an enabled key; it must leave the active hook set and show OFF.
        window._cards[5].click()
        qapp.processEvents()
        assert panel.enable_switch.isChecked() is True
        panel.enable_switch.click()
        panel.save_button.click()
        qapp.processEvents()
        assert store.get(5).enabled is False
        assert 5 not in hook.active_keys
        assert window._cards[5]._state.text() == "OFF"
        assert "1 of 9 shortcuts active" == window._summary_label.text()

        # Clearing an assigned key with Enable on unassigns it.
        window._cards[1].click()
        qapp.processEvents()
        panel.name_edit.setText("Gmail")
        panel.url_edit.setText("https://mail.google.com")
        panel.save_button.click()
        qapp.processEvents()
        assert 1 in hook.active_keys
        panel.name_edit.clear()
        panel.url_edit.clear()
        assert panel.enable_switch.isChecked() is True
        panel.save_button.click()
        qapp.processEvents()
        assert store.get(1).assigned is False
        assert 1 not in hook.active_keys
        assert 1 in hook.captured_keys
        assert window._cards[1]._name.fullText() == "Not assigned"
        assert window._cards[1]._browser.fullText() == "Not set"
        assert "Shortcut cleared" in banner_text(window)

        # The saved browsers survive a new store instance (app restart).
        reloaded = ConfigStore(store.path)
        reloaded.load()
        assert reloaded.get(4).browser == "chrome"
        assert reloaded.get(5).browser == "edge"
        assert reloaded.get(6).enabled is False
        assert reloaded.get(1).assigned is False
    finally:
        controller.shutdown()
        window.close()


def test_editor_rejects_bad_urls_empty_enabled_assignments_and_duplicates(tmp_path: Path, qapp) -> None:
    def configure(store: ConfigStore) -> None:
        store.update_shortcut(9, "GitHub", "https://github.com", "default", "", True)
        store.update_shortcut(7, "Reddit", "https://www.reddit.com", "default", "", True)
        store.update_shortcut(2, "Spotify", "https://open.spotify.com", "default", "", True)

    controller, window, store, hook, _launches = make_window(tmp_path, qapp, configure=configure)
    controller.start_services()
    panel = window._panel
    qapp.processEvents()
    try:
        window._cards[9].click()
        qapp.processEvents()
        panel.name_edit.setText("GitHub")
        panel.url_edit.setText("javascript:alert(1)")
        panel.save_button.click()
        qapp.processEvents()
        assert "http:// or https://" in banner_text(window)
        assert store.get(9).url == "https://github.com"
        assert window._cards[9]._name.fullText() == "GitHub"

        panel.url_edit.setText("https://github.com/odd path")
        panel.save_button.click()
        qapp.processEvents()
        assert "spaces" in banner_text(window)
        assert store.get(9).url == "https://github.com"

        # Blank URL while enabled is a clear error, not a crash.
        window._cards[2].click()
        qapp.processEvents()
        panel.url_edit.clear()
        panel.save_button.click()
        qapp.processEvents()
        assert "or turn off Enable" in banner_text(window)
        assert store.get(2).assigned is True
        assert 2 in hook.active_keys

        # Duplicate URL with different spelling/case/trailing slash.
        panel.name_edit.setText("Reddit again")
        panel.url_edit.setText("HTTPS://WWW.REDDIT.COM/")
        panel.save_button.click()
        qapp.processEvents()
        assert "already assigned to Numpad 7 (Reddit)" in banner_text(window)
        assert store.get(2).name == "Spotify"
        assert store.get(2).url == "https://open.spotify.com"

        # Blank name with a valid URL is rejected too.
        panel.name_edit.setText("   ")
        panel.url_edit.setText("https://example.com/valid")
        panel.save_button.click()
        qapp.processEvents()
        assert "website name" in banner_text(window)
        assert store.get(2).name == "Spotify"
    finally:
        controller.shutdown()
        window.close()


def test_custom_executable_can_be_chosen_and_is_stored_for_that_key(
    tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, window, store, hook, _launches = make_window(tmp_path, qapp)
    controller.start_services()
    panel = window._panel
    qapp.processEvents()
    custom_exe = tmp_path / "Portable Browser" / "portable.exe"
    custom_exe.parent.mkdir(parents=True)
    custom_exe.write_bytes(b"MZ")

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: (str(custom_exe), "Programs (*.exe)"),
    )
    try:
        window._cards[3].click()
        qapp.processEvents()
        browse_index = panel.browser_combo.findData("__browse__")
        assert browse_index >= 0
        panel.browser_combo.setCurrentIndex(browse_index)
        panel._on_browser_activated(browse_index)
        qapp.processEvents()

        assert panel.browser_combo.currentData() == "custom"
        assert panel.current_browser_path() == str(custom_exe)
        assert "Click Save shortcut" in banner_text(window)

        panel.save_button.click()
        qapp.processEvents()
        assert store.get(3).browser == "custom"
        assert store.get(3).browser_path == str(custom_exe)
        assert window._cards[3]._name.fullText() == "Not assigned"
        assert window._cards[3]._browser.fullText() == "Not set"

        # Once the site is filled in, the card shows the custom browser name.
        panel.name_edit.setText("Portable Site")
        panel.url_edit.setText("https://portable.example")
        panel.save_button.click()
        qapp.processEvents()
        assert store.get(3).enabled is True
        assert 3 in hook.active_keys
        assert window._cards[3]._browser.fullText() == "portable"
    finally:
        controller.shutdown()
        window.close()


def test_cancelling_executable_picker_keeps_previous_browser(tmp_path: Path, qapp, monkeypatch) -> None:
    controller, window, store, _hook, _launches = make_window(tmp_path, qapp)
    controller.start_services()
    panel = window._panel
    qapp.processEvents()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: ("", ""))
    try:
        window._cards[4].click()
        qapp.processEvents()
        chrome_index = panel.browser_combo.findData("chrome")
        panel.browser_combo.setCurrentIndex(chrome_index)
        panel._on_browser_activated(chrome_index)
        browse_index = panel.browser_combo.findData("__browse__")
        panel.browser_combo.setCurrentIndex(browse_index)
        panel._on_browser_activated(browse_index)
        qapp.processEvents()
        assert panel.current_browser() == "chrome"
        assert panel.current_browser_path() == ""
        panel.save_button.click()
        qapp.processEvents()
        assert store.get(4).browser == "chrome"
    finally:
        controller.shutdown()
        window.close()


def test_missing_configured_browser_is_kept_and_reported(tmp_path: Path, qapp) -> None:
    browsers_without_firefox = [
        DEFAULT_BROWSER,
        BrowserInfo("chrome", "Google Chrome", str(tmp_path / "chrome.exe")),
    ]

    def launcher(url: str, browser: str, browser_path: str) -> None:
        assert browser == "firefox"
        raise BrowserNotFoundError(
            "Mozilla Firefox was not found on this PC. Open KeyBored and choose another browser for this key."
        )

    controller, window, store, _hook, _launches = make_window(
        tmp_path, qapp, browsers=browsers_without_firefox, launcher=launcher
    )
    store.update_shortcut(4, "YouTube", "https://www.youtube.com", "firefox", "", True)
    controller.start_services()
    panel = window._panel
    qapp.processEvents()
    try:
        window._cards[4].click()
        qapp.processEvents()
        missing_index = panel.browser_combo.findData("firefox")
        assert missing_index >= 0
        assert "not found" in panel.browser_combo.itemText(missing_index)
        assert panel.browser_combo.currentData() == "firefox"

        panel.test_button.click()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and "Mozilla Firefox was not found" not in banner_text(window):
            qapp.processEvents()
            time.sleep(0.01)
        assert "Mozilla Firefox was not found" in banner_text(window)

        # Saving without changing the browser preserves the missing selection.
        panel.name_edit.setText("YouTube")
        panel.save_button.click()
        qapp.processEvents()
        assert store.get(4).browser == "firefox"
        assert panel.current_browser() == "firefox"
    finally:
        controller.shutdown()
        window.close()


def test_test_link_button_launches_selected_browser_and_reports_result(tmp_path: Path, qapp) -> None:
    controller, window, store, _hook, launches = make_window(tmp_path, qapp)
    controller.start_services()
    panel = window._panel
    qapp.processEvents()
    try:
        window._cards[8].click()
        qapp.processEvents()
        panel.url_edit.setText("example.com/preview?x=1#frag")
        panel.browser_combo.setCurrentIndex(panel.browser_combo.findData("edge"))
        panel.test_button.click()
        assert wait_until(lambda: len(launches) == 1, qapp)
        assert launches == [("https://example.com/preview?x=1#frag", "edge", "")]
        assert wait_until(
            lambda: "Test link opened in Microsoft Edge." in banner_text(window), qapp
        )
        # Testing does not save the edited URL or browser.
        assert store.get(8).assigned is False
        assert store.get(8).url == ""
        assert store.get(8).browser == "default"

        # Invalid test URLs show an error locally and never launch anything.
        panel.url_edit.setText("not a url")
        panel.test_button.click()
        qapp.processEvents()
        assert "spaces" in banner_text(window)
        assert len(launches) == 1
    finally:
        controller.shutdown()
        window.close()


def test_startup_switch_uses_controller_and_reverts_on_error(tmp_path: Path, qapp) -> None:
    startup = FakeStartup()
    controller, window, _store, _hook, _launches = make_window(tmp_path, qapp, startup=startup)
    controller.start_services()
    qapp.processEvents()
    try:
        toggle = window._startup_toggle
        assert toggle.isChecked() is False
        toggle.click()
        qapp.processEvents()
        assert startup.enabled is True
        assert toggle.isChecked() is True
        assert controller.startup_enabled is True
        assert "Start with Windows is on" in banner_text(window)

        startup.fail = "Access is denied by policy."
        toggle.click()
        qapp.processEvents()
        assert startup.enabled is True  # The real setting did not change.
        assert toggle.isChecked() is True
        assert controller.startup_enabled is True
        assert "Access is denied by policy" in banner_text(window)
        assert "Access is denied by policy" in window._panel._banner.accessibleName()
    finally:
        controller.shutdown()
        window.close()


def test_closing_window_hides_to_tray_while_shortcuts_stay_active(tmp_path: Path, qapp) -> None:
    def configure(store: ConfigStore) -> None:
        store.update_shortcut(5, "Site Five", "https://five.example", "default", "", True)

    controller, window, _store, hook, _launches = make_window(tmp_path, qapp, configure=configure)
    controller.start_services()
    hidden_events: list[bool] = []
    window.hidden_to_tray.connect(lambda: hidden_events.append(True))
    qapp.processEvents()
    try:
        assert window.isVisible() is True
        window.close()
        qapp.processEvents()
        assert window.isVisible() is False
        assert hidden_events == [True]
        assert controller.hook_running is True
        assert hook.active_keys == {5}
        assert hook.captured_keys == set(range(1, 10))
        assert hook.stop_calls == 0

        window.show_dashboard()
        qapp.processEvents()
        assert window.isVisible() is True
    finally:
        controller.shutdown()
        window.prepare_exit()
        window.close()


def test_hook_signal_pulses_card_and_shows_open_message(tmp_path: Path, qapp) -> None:
    def configure(store: ConfigStore) -> None:
        store.update_shortcut(
            5, "MrBeast", "https://www.youtube.com/@MrBeast", "default", "", True
        )

    controller, window, _store, _hook, _launches = make_window(tmp_path, qapp, configure=configure)
    controller.start_services()
    qapp.processEvents()
    try:
        window._cards[5].click()
        qapp.processEvents()
        window._cards[4].pulse()
        assert window._cards[4].property("flash") == "true"
        controller.shortcut_launched.emit(5)
        qapp.processEvents()
        assert window._cards[5].property("flash") == "true"
        assert "Opened MrBeast in Default browser." in banner_text(window)
    finally:
        controller.shutdown()
        window.close()
