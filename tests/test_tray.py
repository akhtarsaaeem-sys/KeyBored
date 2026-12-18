from __future__ import annotations

from pathlib import Path

from keybored.config import ConfigStore
from keybored.ui.tray import TrayController

from tests.test_controller import FakeStartup
from tests.test_ui import make_window


def test_tray_menu_has_required_actions_and_controls_app(tmp_path: Path, qapp) -> None:
    startup = FakeStartup()

    def configure(store: ConfigStore) -> None:
        store.update_shortcut(5, "Site Five", "https://five.example", "default", "", True)

    controller, window, _store, hook, _launches = make_window(
        tmp_path, qapp, startup=startup, configure=configure
    )
    tray = TrayController(controller, window, qapp)
    controller.start_services()
    qapp.processEvents()
    try:
        labels = [action.text() for action in tray._menu.actions() if not action.isSeparator()]
        assert labels == ["Open Dashboard", "Pause shortcuts", "Start with Windows", "Exit"]
        assert tray.tray_icon.contextMenu() is tray._menu
        assert tray.tray_icon.toolTip() == "KeyBored - shortcuts active"

        # Open Dashboard.
        window.hide()
        qapp.processEvents()
        assert window.isVisible() is False
        tray.open_action.trigger()
        qapp.processEvents()
        assert window.isVisible() is True

        # Pause shortcuts, then Resume shortcuts.
        tray.pause_action.trigger()
        qapp.processEvents()
        assert controller.paused is True
        assert hook.active_keys == set()
        assert hook.captured_keys == set()
        assert tray.pause_action.text() == "Resume shortcuts"
        assert tray.tray_icon.toolTip() == "KeyBored - shortcuts paused"

        tray.pause_action.trigger()
        qapp.processEvents()
        assert controller.paused is False
        assert hook.active_keys == {5}
        assert hook.captured_keys == set(range(1, 10))
        assert tray.pause_action.text() == "Pause shortcuts"
        assert tray.tray_icon.toolTip() == "KeyBored - shortcuts active"

        # Start with Windows toggles on and off.
        tray.startup_action.trigger()
        qapp.processEvents()
        assert startup.enabled is True
        assert controller.startup_enabled is True
        assert tray.startup_action.isChecked() is True

        # A registry error reverts the check mark and leaves the real state alone.
        startup.fail = "Access is denied by policy."
        tray.startup_action.trigger()
        qapp.processEvents()
        assert startup.enabled is True
        assert controller.startup_enabled is True
        assert tray.startup_action.isChecked() is True

        startup.fail = None
        tray.startup_action.trigger()
        qapp.processEvents()
        assert startup.enabled is False
        assert controller.startup_enabled is False
        assert tray.startup_action.isChecked() is False
    finally:
        tray.hide()
        controller.shutdown()
        window.prepare_exit()
        window.close()


def test_tray_pause_is_disabled_when_keyboard_hook_failed(tmp_path: Path, qapp) -> None:
    controller, window, _store, hook, _launches = make_window(tmp_path, qapp)
    hook.fail = "Hook blocked."
    tray = TrayController(controller, window, qapp)
    controller.start_services()
    qapp.processEvents()
    try:
        assert controller.hook_running is False
        assert tray.pause_action.isEnabled() is False
        assert tray.tray_icon.toolTip() == "KeyBored - keyboard detection off"
    finally:
        tray.hide()
        controller.shutdown()
        window.prepare_exit()
        window.close()
