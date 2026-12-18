"""Inline editor for one numpad shortcut."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..browsers import BrowserInfo, SPEC_BY_ID, browser_label, custom_browser_info
from ..config import MAX_NAME_LENGTH, Shortcut, ValidationError, normalize_url
from ..theme import (
    AMBER,
    AMBER_BG,
    FAINT,
    GREEN,
    GREEN_BG,
    MUTED,
    TEXT,
)
from .widgets import MessageBanner, ToggleSwitch

_BROWSE_VALUE = "__browse__"


class ShortcutPanel(QFrame):
    save_requested = Signal(int, str, str, str, str, bool)
    test_requested = Signal(int, str, str, str)

    def __init__(
        self,
        browsers_provider: Callable[[], Iterable[BrowserInfo]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._browsers_provider = browsers_provider
        self._browsers: list[BrowserInfo] = []
        self._current_key = 7
        self._current_shortcut: Shortcut | None = None
        self._custom_path = ""
        self._previous_browser_index = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(0)

        # Header.
        header = QHBoxLayout()
        header.setSpacing(8)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._title = QLabel("Numpad 7", self)
        self._title.setObjectName("panelTitle")
        self._subtitle = QLabel("Choose what this key opens.", self)
        self._subtitle.setObjectName("sectionSubtitle")
        title_col.addWidget(self._title)
        title_col.addWidget(self._subtitle)
        header.addLayout(title_col)
        header.addStretch(1)
        self._status = QLabel("Enabled", self)
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self._status, 0, Qt.AlignmentFlag.AlignVCenter)
        self._key_chip = QLabel("7", self)
        self._key_chip.setFixedSize(38, 38)
        self._key_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._key_chip.setStyleSheet(
            "background-color: #F1F0EC; color: #1C1C1A; border: none; border-radius: 12px; "
            "font-size: 17px; font-weight: 700;"
        )
        header.addWidget(self._key_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        self._banner = MessageBanner(self)
        outer.addSpacing(8)
        outer.addWidget(self._banner)
        outer.addSpacing(10)

        # Website name.
        self._name_caption = self._caption("WEBSITE NAME")
        outer.addWidget(self._name_caption)
        outer.addSpacing(5)
        self.name_edit = QLineEdit(self)
        self.name_edit.setObjectName("field")
        self.name_edit.setPlaceholderText("e.g. GitHub")
        self.name_edit.setMaxLength(MAX_NAME_LENGTH)
        self.name_edit.setClearButtonEnabled(True)
        self.name_edit.setAccessibleName("Website name")
        outer.addWidget(self.name_edit)
        outer.addSpacing(11)

        # Website URL.
        self._url_caption = self._caption("WEBSITE URL")
        outer.addWidget(self._url_caption)
        outer.addSpacing(5)
        self.url_edit = QLineEdit(self)
        self.url_edit.setObjectName("field")
        self.url_edit.setPlaceholderText("https://example.com/page")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.setAccessibleName("Website URL")
        outer.addWidget(self.url_edit)
        outer.addSpacing(11)

        # Browser.
        self._browser_caption = self._caption("OPEN WITH")
        outer.addWidget(self._browser_caption)
        outer.addSpacing(5)
        self.browser_combo = QComboBox(self)
        self.browser_combo.setObjectName("browserCombo")
        self.browser_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browser_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.browser_combo.setMaxVisibleItems(12)
        self.browser_combo.setAccessibleName("Browser for this shortcut")
        self.browser_combo.activated.connect(self._on_browser_activated)
        outer.addWidget(self.browser_combo)
        outer.addSpacing(12)

        # Enable switch.
        enable_row = QHBoxLayout()
        enable_row.setSpacing(10)
        enable_text = QVBoxLayout()
        enable_text.setSpacing(1)
        enable_title = QLabel("Enable shortcut", self)
        enable_title.setObjectName("rowTitle")
        enable_hint = QLabel("When off, pressing this key does nothing.", self)
        enable_hint.setObjectName("rowHint")
        enable_text.addWidget(enable_title)
        enable_text.addWidget(enable_hint)
        enable_row.addLayout(enable_text, 1)
        self.enable_switch = ToggleSwitch(self)
        self.enable_switch.setAccessibleName("Enable shortcut")
        enable_row.addWidget(self.enable_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(enable_row)
        outer.addSpacing(14)

        # Actions.
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.save_button = QPushButton("Save shortcut", self)
        self.save_button.setObjectName("primaryButton")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setFixedHeight(42)
        self.save_button.setDefault(True)
        self.save_button.setAutoDefault(True)
        self.test_button = QPushButton("Test link", self)
        self.test_button.setObjectName("secondaryButton")
        self.test_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_button.setFixedHeight(42)
        self.test_button.setMinimumWidth(96)
        actions.addWidget(self.save_button, 1)
        actions.addWidget(self.test_button, 0)
        outer.addLayout(actions)
        outer.addStretch(1)

        self.save_button.clicked.connect(self._on_save_clicked)
        self.test_button.clicked.connect(self._on_test_clicked)
        self.name_edit.returnPressed.connect(self._on_save_clicked)
        self.url_edit.returnPressed.connect(self._on_save_clicked)
        self.url_edit.textChanged.connect(self._update_status_preview)
        self.enable_switch.toggled.connect(self._update_status_preview)

    @property
    def current_key(self) -> int:
        return self._current_key

    def _caption(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("fieldLabel")
        return label

    # -------------------------------------------------------------- public API
    def set_shortcut(self, shortcut: Shortcut, *, clear_message: bool = True) -> None:
        self._current_key = shortcut.key
        self._current_shortcut = shortcut
        self._custom_path = shortcut.browser_path if shortcut.browser == "custom" else ""

        self._title.setText(f"Numpad {shortcut.key}")
        self._key_chip.setText(str(shortcut.key))

        self.name_edit.blockSignals(True)
        self.url_edit.blockSignals(True)
        self.enable_switch.blockSignals(True)
        self.name_edit.setText(shortcut.name)
        self.url_edit.setText(shortcut.url)
        # An empty key starts with Enable on, so filling in a site and saving
        # makes the shortcut work right away. Saved disabled keys stay off.
        self.enable_switch.set_state(True if not shortcut.assigned else shortcut.enabled, animate=False)
        self.name_edit.blockSignals(False)
        self.url_edit.blockSignals(False)
        self.enable_switch.blockSignals(False)

        self._populate_browsers(shortcut.browser, shortcut.browser_path)
        if clear_message:
            self._banner.clear()
        self._update_status_preview()

    def mark_saved(self, shortcut: Shortcut) -> None:
        self.set_shortcut(shortcut, clear_message=False)
        if not shortcut.assigned:
            text = f"Shortcut cleared. Numpad {shortcut.key} is now unassigned."
            kind = "info"
        elif shortcut.enabled:
            text = f"Saved. Press Numpad {shortcut.key} in any app to open {shortcut.name}."
            kind = "success"
        else:
            text = f"Saved. This shortcut is off. Pressing Numpad {shortcut.key} will do nothing."
            kind = "info"
        self.show_message(text, kind, 3600)

    def show_message(self, text: str, kind: str = "success", timeout: int = 5000) -> None:
        self._banner.show_message(text, kind, timeout)

    def clear_message(self) -> None:
        self._banner.clear()

    def current_browser(self) -> str:
        data = self.browser_combo.currentData()
        if not isinstance(data, str) or data == _BROWSE_VALUE or not data:
            return "default"
        return data

    def current_browser_path(self) -> str:
        return self._custom_path if self.current_browser() == "custom" else ""

    # --------------------------------------------------------------- browsers
    def _populate_browsers(self, selected_id: str, selected_path: str) -> None:
        try:
            self._browsers = list(self._browsers_provider())
        except Exception:
            self._browsers = []
        installed_ids = {info.id for info in self._browsers if info.id != "default"}

        combo = self.browser_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Default browser", "default")
        for info in self._browsers:
            if info.id != "default":
                combo.addItem(info.name, info.id)

        if selected_id not in ("default", "custom") and selected_id not in installed_ids:
            spec = SPEC_BY_ID.get(selected_id)
            name = spec.name if spec else selected_id
            combo.addItem(f"{name} (not found)", selected_id)

        if selected_id == "custom":
            info = custom_browser_info(selected_path)
            label = info.name if info else "Custom browser"
            if info:
                expanded = os.path.expandvars(os.path.expanduser(info.path))
                if not os.path.isfile(expanded):
                    label += " (not found)"
            combo.addItem(f"Custom: {label}", "custom")

        combo.insertSeparator(combo.count())
        combo.addItem("Choose executable…", _BROWSE_VALUE)

        index = combo.findData(selected_id)
        if index < 0:
            index = 0
        combo.setCurrentIndex(index)
        combo.blockSignals(False)
        if combo.currentData() != _BROWSE_VALUE:
            self._previous_browser_index = index

    def _on_browser_activated(self, index: int) -> None:
        value = self.browser_combo.itemData(index)
        if value != _BROWSE_VALUE:
            self._previous_browser_index = index
            return
        self._choose_executable()

    def _choose_executable(self) -> None:
        start_dir = ""
        if self._custom_path:
            candidate = os.path.expandvars(os.path.expanduser(self._custom_path))
            if os.path.isdir(os.path.dirname(candidate)):
                start_dir = os.path.dirname(candidate)
        if not start_dir:
            start_dir = os.environ.get("PROGRAMFILES") or str(Path.home())

        path, _filter = QFileDialog.getOpenFileName(
            self,
            "Choose browser executable",
            start_dir,
            "Programs (*.exe);;All files (*)",
        )
        if not path:
            self.browser_combo.setCurrentIndex(max(0, self._previous_browser_index))
            return

        self._custom_path = os.path.normpath(path)
        self._populate_browsers("custom", self._custom_path)
        self.show_message(
            f"Selected {Path(self._custom_path).name}. Click Save shortcut to keep it for Numpad {self._current_key}.",
            "info",
            0,
        )

    # ---------------------------------------------------------------- actions
    def _update_status_preview(self, *_args: object) -> None:
        enabled = self.enable_switch.isChecked()
        has_url = bool(self.url_edit.text().strip())
        if not has_url:
            text, fg, bg = "Unassigned", AMBER, AMBER_BG
        elif enabled:
            text, fg, bg = "Enabled", GREEN, GREEN_BG
        else:
            text, fg, bg = "Disabled", MUTED, "#F1F0EC"
        self._status.setText(text)
        self._status.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: none; border-radius: 10px; "
            "padding: 4px 9px; font-size: 11px; font-weight: 650;"
        )

    def _on_save_clicked(self) -> None:
        self.save_requested.emit(
            self._current_key,
            self.name_edit.text(),
            self.url_edit.text(),
            self.current_browser(),
            self.current_browser_path(),
            self.enable_switch.isChecked(),
        )

    def _on_test_clicked(self) -> None:
        try:
            url = normalize_url(self.url_edit.text())
        except ValidationError as exc:
            self.show_message(str(exc), "error", 6500)
            return
        self.test_requested.emit(
            self._current_key,
            url,
            self.current_browser(),
            self.current_browser_path(),
        )
