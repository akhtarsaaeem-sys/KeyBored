"""Main dashboard window."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..browsers import browser_label
from ..config import SHORTCUT_KEYS, ConfigError, Shortcut, ValidationError
from ..controller import AppController
from ..resources import asset_path
from ..theme import AMBER, AMBER_BG, GREEN, GREEN_BG
from .config_panel import ShortcutPanel
from .widgets import KeyCard, ToggleSwitch

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    hidden_to_tray = Signal()

    def __init__(self, controller: AppController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._selected_key: int | None = None
        self._quitting = False

        self.setWindowTitle("KeyBored")
        self.setMinimumSize(940, 680)

        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(26, 18, 26, 20)
        outer.setSpacing(0)

        outer.addLayout(self._build_header())
        outer.addSpacing(12)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        cards_row.addWidget(self._build_keypad_card(), 5)
        self._panel = ShortcutPanel(self._controller.refresh_browsers, self)
        cards_row.addWidget(self._panel, 4)
        outer.addLayout(cards_row, 1)
        outer.addSpacing(12)

        outer.addWidget(self._build_startup_strip())

        self._panel.save_requested.connect(self._on_save_requested)
        self._panel.test_requested.connect(self._on_test_requested)
        controller.state_changed.connect(self._refresh_state)
        controller.shortcut_launched.connect(self._on_shortcut_launched)
        controller.shortcut_failed.connect(self._on_shortcut_failed)
        controller.test_finished.connect(self._on_test_finished)
        controller.error_occurred.connect(self._on_error)

        self._load_cards()
        self._select_key(7)
        self._refresh_state()
        self._apply_initial_geometry()

    # ------------------------------------------------------------------- build
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(11)

        logo = QLabel(self)
        logo.setFixedSize(42, 42)
        pixmap = QPixmap(str(asset_path("keybored.png")))
        if not pixmap.isNull():
            logo.setPixmap(
                pixmap.scaled(
                    42,
                    42,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        header.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)

        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("KeyBored", self)
        title.setObjectName("appTitle")
        subtitle = QLabel("Your numpad, one tap from the web.", self)
        subtitle.setObjectName("appSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)

        self._status_chip = QFrame(self)
        self._status_chip.setObjectName("statusChip")
        chip_layout = QHBoxLayout(self._status_chip)
        chip_layout.setContentsMargins(11, 5, 12, 5)
        chip_layout.setSpacing(6)
        self._status_dot = QLabel("●", self._status_chip)
        self._status_dot.setStyleSheet(
            "background: transparent; border: none; font-size: 10px; color: #238A59;"
        )
        self._status_text = QLabel("Shortcuts active", self._status_chip)
        chip_layout.addWidget(self._status_dot)
        chip_layout.addWidget(self._status_text)
        header.addWidget(self._status_chip, 0, Qt.AlignmentFlag.AlignVCenter)

        self._pause_button = QPushButton("Pause", self)
        self._pause_button.setObjectName("pauseButton")
        self._pause_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pause_button.setToolTip(
            "Temporarily stop all numpad shortcuts. Numpad keys type normally while paused."
        )
        self._pause_button.clicked.connect(self._on_pause_clicked)
        header.addWidget(self._pause_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return header

    def _build_keypad_card(self) -> QFrame:
        card = QFrame(self)
        card.setObjectName("card")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Numpad shortcuts", card)
        title.setObjectName("sectionTitle")
        subtitle = QLabel("Press a numpad key from any app. Click a key to edit it.", card)
        subtitle.setObjectName("sectionSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles, 1)
        hint = QLabel("NumLock must be on", card)
        hint.setObjectName("hintChip")
        head.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(head)
        layout.addSpacing(12)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self._cards: dict[int, KeyCard] = {}
        self._card_group = QButtonGroup(self)
        self._card_group.setExclusive(True)

        rows = ((7, 8, 9), (4, 5, 6), (1, 2, 3))
        for row, keys in enumerate(rows):
            grid.setRowStretch(row, 1)
            for col, key in enumerate(keys):
                grid.setColumnStretch(col, 1)
                card_widget = KeyCard(key, card)
                self._card_group.addButton(card_widget, key)
                card_widget.clicked.connect(
                    lambda _checked=False, k=key: self._select_key(k)
                )
                self._cards[key] = card_widget
                grid.addWidget(card_widget, row, col)
        layout.addLayout(grid, 1)
        layout.addSpacing(10)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer_left = QLabel("Shortcuts stay active while KeyBored is in the tray.", card)
        footer_left.setObjectName("summaryLabel")
        self._summary_label = QLabel("", card)
        self._summary_label.setObjectName("summaryLabel")
        footer.addWidget(footer_left)
        footer.addStretch(1)
        footer.addWidget(self._summary_label)
        layout.addLayout(footer)
        return card

    def _build_startup_strip(self) -> QFrame:
        strip = QFrame(self)
        strip.setObjectName("startupStrip")
        layout = QHBoxLayout(strip)
        layout.setContentsMargins(20, 10, 16, 10)
        layout.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        title = QLabel("Start with Windows", strip)
        title.setObjectName("rowTitle")
        hint = QLabel("Open quietly in the notification area when you sign in.", strip)
        hint.setObjectName("rowHint")
        text_col.addWidget(title)
        text_col.addWidget(hint)
        layout.addLayout(text_col, 1)

        self._startup_toggle = ToggleSwitch(strip)
        self._startup_toggle.setAccessibleName("Start with Windows")
        self._startup_toggle.setToolTip("Start KeyBored automatically when you sign in to Windows.")
        self._startup_toggle.toggled.connect(self._on_startup_toggled)
        layout.addWidget(self._startup_toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        return strip

    def _apply_initial_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1140, 800)
            return
        available = screen.availableGeometry()
        width = min(1140, max(self.minimumWidth(), available.width() - 80))
        height = min(800, max(self.minimumHeight(), available.height() - 80))
        self.resize(width, height)
        frame = self.frameGeometry()
        frame.moveCenter(available.center())
        self.move(frame.topLeft())

    # -------------------------------------------------------------- card state
    def _load_cards(self) -> None:
        snapshot = self._controller.store.snapshot()
        for key in SHORTCUT_KEYS:
            shortcut = snapshot.shortcuts.get(key) or Shortcut(
                key=key, name="", url="", enabled=False
            )
            self._cards[key].set_shortcut(shortcut)

    def _select_key(self, key: int) -> None:
        if key not in self._cards:
            return
        self._cards[key].setChecked(True)
        if key == self._selected_key and self._panel.current_key == key:
            return
        self._selected_key = key
        shortcut = self._controller.shortcut(key) or Shortcut(
            key=key, name="", url="", enabled=False
        )
        self._panel.set_shortcut(shortcut, clear_message=True)

    def _refresh_state(self) -> None:
        paused = self._controller.paused
        running = self._controller.hook_running

        if not running:
            chip_text = "Keyboard detection off"
            chip_fg, chip_bg, chip_border = AMBER, AMBER_BG, "#EFDBC0"
            pause_text = "Unavailable"
            summary = "Keyboard detection is off"
        elif paused:
            chip_text = "Shortcuts paused"
            chip_fg, chip_bg, chip_border = AMBER, AMBER_BG, "#EFDBC0"
            pause_text = "Resume"
            summary = "All shortcuts are paused"
        else:
            chip_text = "Shortcuts active"
            chip_fg, chip_bg, chip_border = GREEN, GREEN_BG, "#CBE6D5"
            pause_text = "Pause"
            active = len(self._controller.store.active_keys())
            summary = f"{active} of 9 shortcuts active"

        self._status_text.setText(chip_text)
        self._status_text.setStyleSheet(
            f"background: transparent; border: none; color: {chip_fg}; "
            "font-size: 12px; font-weight: 650;"
        )
        self._status_dot.setStyleSheet(
            f"background: transparent; border: none; color: {chip_fg}; font-size: 10px;"
        )
        self._status_chip.setStyleSheet(
            f"QFrame#statusChip {{ background-color: {chip_bg}; border: 1px solid {chip_border}; "
            f"border-radius: 14px; }}"
        )
        self._pause_button.setText(pause_text)
        self._pause_button.setEnabled(running)
        self._pause_button.setToolTip(
            "Temporarily stop all numpad shortcuts. Numpad keys type normally while paused."
            if not paused
            else "Turn numpad shortcuts back on."
        )
        self._summary_label.setText(summary)
        self._startup_toggle.set_state(self._controller.startup_enabled, animate=False)

    # ----------------------------------------------------------------- actions
    def _on_pause_clicked(self) -> None:
        if self._controller.hook_running:
            self._controller.toggle_paused()

    def _on_startup_toggled(self, checked: bool) -> None:
        ok, message = self._controller.set_startup(checked)
        if ok:
            self._panel.show_message(message, "success", 3600)
        else:
            self._panel.show_message(message, "error", 8000)
            self._refresh_state()

    def _on_save_requested(
        self,
        key: int,
        name: str,
        url: str,
        browser: str,
        browser_path: str,
        enabled: bool,
    ) -> None:
        try:
            saved = self._controller.save_shortcut(
                key, name, url, browser, browser_path, enabled
            )
        except (ValidationError, ConfigError) as exc:
            self._panel.show_message(str(exc), "error", 7500)
            return
        self._cards[key].set_shortcut(saved)
        self._panel.mark_saved(saved)
        self._refresh_state()

    def _on_test_requested(self, key: int, url: str, browser: str, browser_path: str) -> None:
        try:
            self._controller.test_shortcut(key, url, browser, browser_path)
        except ValidationError as exc:
            self._panel.show_message(str(exc), "error", 7000)
            return
        self._panel.show_message("Opening test link…", "info", 0)

    def _on_test_finished(self, key: int, ok: bool, message: str) -> None:
        if key == self._panel.current_key:
            self._panel.show_message(message, "success" if ok else "error", 4200 if ok else 8000)

    def _on_shortcut_launched(self, key: int) -> None:
        card = self._cards.get(key)
        if card is not None:
            card.pulse()
        if key == self._panel.current_key:
            shortcut = self._controller.shortcut(key)
            if shortcut is not None and shortcut.assigned:
                label = browser_label(shortcut.browser, shortcut.browser_path)
                self._panel.show_message(f"Opened {shortcut.name} in {label}.", "success", 2600)

    def _on_shortcut_failed(self, key: int, message: str) -> None:
        if key == self._panel.current_key:
            self._panel.show_message(message, "error", 8500)

    def _on_error(self, title: str, message: str) -> None:
        log.error("%s: %s", title, message)
        self._panel.show_message(message, "error", 10000)

    # --------------------------------------------------------------- window API
    def show_dashboard(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def show_global_message(self, text: str, kind: str = "info", timeout: int = 6000) -> None:
        self._panel.show_message(text, kind, timeout)

    def prepare_exit(self) -> None:
        self._quitting = True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._quitting:
            event.accept()
            return
        event.ignore()
        self.hide()
        self.hidden_to_tray.emit()
