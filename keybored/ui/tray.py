"""System tray icon, menu, and notifications."""

from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ..controller import AppController
from ..resources import asset_path
from .main_window import MainWindow


class TrayController(QObject):
    def __init__(
        self,
        controller: AppController,
        window: MainWindow,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._window = window
        self._tray_hint_shown = False

        self._icon = QIcon(str(asset_path("keybored.ico")))
        self.tray_icon = QSystemTrayIcon(self._icon, self)
        self.tray_icon.setToolTip("KeyBored")

        self._menu = QMenu()
        self.open_action = QAction("Open Dashboard", self._menu)
        self.pause_action = QAction("Pause shortcuts", self._menu)
        self.startup_action = QAction("Start with Windows", self._menu)
        self.startup_action.setCheckable(True)
        self.exit_action = QAction("Exit", self._menu)

        self.open_action.triggered.connect(self._open_dashboard)
        self.pause_action.triggered.connect(self._on_pause_triggered)
        self.startup_action.triggered.connect(self._on_startup_triggered)
        self.exit_action.triggered.connect(self._exit)

        self._menu.addAction(self.open_action)
        self._menu.addAction(self.pause_action)
        self._menu.addAction(self.startup_action)
        self._menu.addSeparator()
        self._menu.addAction(self.exit_action)
        self.tray_icon.setContextMenu(self._menu)

        self.tray_icon.activated.connect(self._on_activated)
        controller.state_changed.connect(self._refresh)
        controller.shortcut_failed.connect(self._on_shortcut_failed)
        controller.error_occurred.connect(self._on_error)
        window.hidden_to_tray.connect(self._on_hidden_to_tray)
        self._refresh()

    def show(self) -> None:
        self.tray_icon.show()

    def hide(self) -> None:
        self.tray_icon.hide()

    def show_message(
        self,
        title: str,
        message: str,
        kind: str = "info",
        timeout: int = 6000,
    ) -> None:
        if not self.tray_icon.isVisible() or not QSystemTrayIcon.supportsMessages():
            return
        icons = {
            "info": QSystemTrayIcon.MessageIcon.Information,
            "warning": QSystemTrayIcon.MessageIcon.Warning,
            "error": QSystemTrayIcon.MessageIcon.Critical,
        }
        self.tray_icon.showMessage(title, message, icons.get(kind, icons["info"]), timeout)

    def _refresh(self) -> None:
        running = self._controller.hook_running
        paused = self._controller.paused
        if not running:
            self.pause_action.setText("Pause shortcuts")
            self.pause_action.setEnabled(False)
            tip = "KeyBored - keyboard detection off"
        elif paused:
            self.pause_action.setText("Resume shortcuts")
            self.pause_action.setEnabled(True)
            tip = "KeyBored - shortcuts paused"
        else:
            self.pause_action.setText("Pause shortcuts")
            self.pause_action.setEnabled(True)
            tip = "KeyBored - shortcuts active"
        self.tray_icon.setToolTip(tip)

        self.startup_action.blockSignals(True)
        self.startup_action.setChecked(self._controller.startup_enabled)
        self.startup_action.blockSignals(False)

    def _open_dashboard(self) -> None:
        self._window.show_dashboard()

    def _on_pause_triggered(self) -> None:
        if self._controller.hook_running:
            self._controller.toggle_paused()

    def _on_startup_triggered(self, checked: bool) -> None:
        ok, message = self._controller.set_startup(checked)
        if ok:
            if self._window.isVisible():
                self._window.show_global_message(message, "success", 3600)
        else:
            self._refresh()
            self.show_message("Start with Windows was not changed", message, "error", 7000)
            if self._window.isVisible():
                self._window.show_global_message(message, "error", 8000)

    def _on_shortcut_failed(self, key: int, message: str) -> None:
        shortcut = self._controller.shortcut(key)
        name = shortcut.name if shortcut is not None and shortcut.name else f"Numpad {key}"
        self.show_message(f"{name} did not open", message, "warning", 7000)

    def _on_error(self, title: str, message: str) -> None:
        self.show_message(title, message, "error", 9000)

    def _on_hidden_to_tray(self) -> None:
        if self._tray_hint_shown:
            return
        self._tray_hint_shown = True
        self.show_message(
            "KeyBored is still running",
            "Shortcuts stay active from the system tray. Open KeyBored from the tray to pause or exit.",
            "info",
            4500,
        )

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._open_dashboard()

    def _exit(self) -> None:
        self._window.prepare_exit()
        try:
            self._controller.shutdown()
        finally:
            self.hide()
            QApplication.quit()
