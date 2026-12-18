"""Application entry point."""

from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_ID, APP_NAME, __version__
from .config import ConfigStore
from .controller import AppController
from .logging_setup import configure_logging
from .resources import asset_path
from .single_instance import SingleInstance
from .theme import build_stylesheet
from .ui.main_window import MainWindow
from .ui.tray import TrayController

log = logging.getLogger(__name__)


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        log.debug("Could not set the Windows application ID", exc_info=True)


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv if argv is None else argv)
    background = "--background" in raw_args
    qt_args = [arg for arg in raw_args if arg != "--background"]

    configure_logging()
    log.info("Starting KeyBored %s (background=%s)", __version__, background)
    _set_windows_app_id()

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    app = QApplication(qt_args)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI Variable Text", 10))
    app.setStyleSheet(build_stylesheet())
    icon_file = asset_path("keybored.ico")
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))
    app.setQuitOnLastWindowClosed(False)

    instance = SingleInstance()
    if not instance.acquire():
        log.info("Another KeyBored instance is already running")
        if not background:
            QMessageBox.information(
                None,
                APP_NAME,
                "KeyBored is already running.\n\nOpen it from the system tray.",
            )
        return 0

    controller: AppController | None = None
    tray: TrayController | None = None
    window: MainWindow | None = None
    try:
        store = ConfigStore()
        store.load()
        log.info(
            "Settings loaded from %s (%d active shortcut(s))",
            store.path,
            len(store.active_keys()),
        )
        if store.last_error:
            log.warning("Configuration load problem: %s", store.last_error)

        controller = AppController(store)
        window = MainWindow(controller)
        tray = TrayController(controller, window, app)

        def cleanup() -> None:
            if controller is not None:
                controller.shutdown()
            if tray is not None:
                tray.hide()

        app.aboutToQuit.connect(cleanup)
        tray.show()
        controller.start_services()

        if store.last_error:
            tray.show_message("KeyBored settings", store.last_error, "warning", 8000)
            if controller.hook_running or not background:
                window.show_global_message(store.last_error, "warning", 9000)

        if not background:
            window.show()
            window.raise_()
            window.activateWindow()

        exit_code = app.exec()
        log.info("KeyBored exited with code %s", exit_code)
        return exit_code
    except Exception:
        log.exception("KeyBored could not start")
        if not background:
            QMessageBox.critical(
                None,
                APP_NAME,
                "KeyBored could not start.\n\nSee the log file in %LOCALAPPDATA%\\KeyBored\\logs.",
            )
        return 1
    finally:
        if controller is not None:
            try:
                controller.shutdown()
            except Exception:
                log.exception("Error during controller shutdown")
        instance.release()
