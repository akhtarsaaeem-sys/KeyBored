"""Reusable interface pieces: key cards, switches, banners, and elided labels."""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..browsers import browser_label
from ..config import Shortcut
from ..theme import (
    BLUE,
    BLUE_BG,
    FAINT,
    GREEN,
    GREEN_BG,
    MUTED,
    RED,
    RED_BG,
    AMBER,
    AMBER_BG,
    TEXT,
    browser_color,
    browser_short_label,
    site_badge,
)


class ElidedLabel(QLabel):
    """A one-line label that adds an ellipsis instead of clipping or growing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)

    def setFullText(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        self._refresh()

    def fullText(self) -> str:
        return self._full_text

    def resizeEvent(self, event: QEvent) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        width = max(0, self.width())
        self.setText(self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, width))


class ToggleSwitch(QAbstractButton):
    """Small animated on/off switch matching the neutral theme."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._offset = 0.0
        self._animation = QPropertyAnimation(self, b"offset", self)
        self._animation.setDuration(150)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._offset)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def set_state(self, checked: bool, *, animate: bool = False) -> None:
        """Set state without firing user-change handlers."""
        checked = bool(checked)
        if animate:
            self.setChecked(checked)
            return
        self._animation.stop()
        self.blockSignals(True)
        super().setChecked(checked)
        self.blockSignals(False)
        self._set_offset(1.0 if checked else 0.0)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(46, 28)

    def paintEvent(self, event: QEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)

        off_color = QColor("#D9D8D2")
        on_color = QColor("#1F1F1D")
        blend = self._offset
        color = QColor(
            round(off_color.red() + (on_color.red() - off_color.red()) * blend),
            round(off_color.green() + (on_color.green() - off_color.green()) * blend),
            round(off_color.blue() + (on_color.blue() - off_color.blue()) * blend),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        radius = track.height() / 2.0
        painter.drawRoundedRect(track, radius, radius)

        knob = 22.0
        x = 3.0 + self._offset * (self.width() - knob - 6.0)
        y = (self.height() - knob) / 2.0
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, y, knob, knob))

        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(31, 31, 29, 90))
            painter.drawRoundedRect(track.adjusted(-1.5, -1.5, 1.5, 1.5), radius + 1.5, radius + 1.5)
        painter.end()


class MessageBanner(QFrame):
    """Inline status message with a small fade-in and fade-out."""

    _COLORS = {
        "success": (GREEN_BG, "#CBE6D5", GREEN),
        "error": (RED_BG, "#F1C9C9", RED),
        "warning": (AMBER_BG, "#F0DCC2", AMBER),
        "info": (BLUE_BG, "#CCDDEC", BLUE),
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 8, 11, 8)
        layout.setSpacing(9)

        self._dot = QLabel(self)
        self._dot.setFixedSize(8, 8)
        self._dot.setStyleSheet("border: none; border-radius: 4px;")
        layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignTop)

        self._label = QLabel(self)
        self._label.setWordWrap(True)
        self._label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._label.setStyleSheet("background: transparent; border: none; font-size: 12px;")
        layout.addWidget(self._label, 1)

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)

        self._fade_in = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade_in.setDuration(170)
        self._fade_in.setStartValue(0.0)
        self._fade_in.setEndValue(1.0)
        self._fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._fade_out = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade_out.setDuration(180)
        self._fade_out.setEndValue(0.0)
        self._fade_out.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_out.finished.connect(self._on_fade_out_finished)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_away)

    def show_message(self, text: str, kind: str = "success", timeout: int = 5000) -> None:
        bg, border, fg = self._COLORS.get(kind, self._COLORS["info"])
        self.setStyleSheet(
            f"QFrame#banner {{ background-color: {bg}; border: 1px solid {border}; border-radius: 11px; }}"
        )
        self._dot.setStyleSheet(f"background-color: {fg}; border: none; border-radius: 4px;")
        self._label.setStyleSheet(
            f"background: transparent; border: none; color: {fg}; font-size: 12px;"
        )
        self._label.setText(text)
        self.setAccessibleName(text)

        self._timer.stop()
        self._fade_in.stop()
        self._fade_out.stop()
        self._effect.setOpacity(0.0)
        self.show()
        self._fade_in.start()
        if timeout > 0:
            self._timer.start(timeout)

    def clear(self) -> None:
        self._timer.stop()
        self._fade_in.stop()
        self._fade_out.stop()
        self._effect.setOpacity(0.0)
        self.hide()

    def _fade_away(self) -> None:
        self._fade_in.stop()
        self._fade_out.stop()
        self._fade_out.setStartValue(self._effect.opacity())
        self._fade_out.start()

    def _on_fade_out_finished(self) -> None:
        if self._effect.opacity() <= 0.01:
            self.hide()


class KeyCard(QPushButton):
    """One clickable card in the 3 x 3 keypad."""

    def __init__(self, key: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self._shortcut: Shortcut | None = None

        self.setObjectName("keyCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(102)
        self.setMinimumWidth(140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setProperty("flash", "false")
        self.setAccessibleName(f"Numpad {key}")

        root = QVBoxLayout(self)
        root.setContentsMargins(15, 12, 15, 12)
        root.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._number = QLabel(str(key), self)
        self._number.setObjectName("keyNumber")
        self._number.setFixedSize(27, 27)
        self._number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self._number)
        top.addStretch(1)
        self._badge = QLabel(self)
        self._badge.setFixedSize(32, 32)
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self._badge)
        root.addLayout(top)
        root.addStretch(1)

        self._name = ElidedLabel(self)
        self._name.setObjectName("keyName")
        self._name.setFixedHeight(24)
        root.addWidget(self._name)
        root.addSpacing(5)

        bottom = QHBoxLayout()
        bottom.setSpacing(0)
        self._browser_dot = QLabel(self)
        self._browser_dot.setFixedSize(7, 7)
        bottom.addWidget(self._browser_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom.addSpacing(6)
        self._browser = ElidedLabel(self)
        self._browser.setObjectName("browserTag")
        self._browser.setFixedHeight(18)
        bottom.addWidget(self._browser, 1)
        self._state = QLabel(self)
        self._state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bottom.addWidget(self._state, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(bottom)

        for child in (
            self._number,
            self._badge,
            self._name,
            self._browser_dot,
            self._browser,
            self._state,
        ):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setSingleShot(True)
        self._pulse_timer.timeout.connect(self._end_pulse)

    @property
    def shortcut(self) -> Shortcut | None:
        return self._shortcut

    def set_shortcut(self, shortcut: Shortcut) -> None:
        self._shortcut = shortcut
        assigned = shortcut.assigned
        active = assigned and shortcut.enabled
        title = shortcut.display_name if assigned else "Not assigned"
        self._name.setFullText(title)

        letters, badge_bg, badge_fg = site_badge(shortcut)
        self._badge.setText(letters)
        self._badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_fg}; border: none; "
            "border-radius: 16px; font-size: 13px; font-weight: 700;"
        )

        if active:
            self._number.setStyleSheet(
                "background-color: #1F1F1D; color: #FFFFFF; border: none; border-radius: 9px;"
            )
            self._name.setStyleSheet("color: #1C1C1A;")
        else:
            self._number.setStyleSheet(
                "background-color: #EFEEEA; color: #93928C; border: none; border-radius: 9px;"
            )
            self._name.setStyleSheet("color: #999892;")

        if assigned:
            self._browser.setFullText(browser_short_label(shortcut.browser, shortcut.browser_path))
            self._browser_dot.setVisible(True)
            self._browser_dot.setStyleSheet(
                f"background-color: {browser_color(shortcut.browser)}; border: none; border-radius: 3px;"
            )
        else:
            self._browser.setFullText("Not set")
            self._browser_dot.setVisible(False)

        if active or not assigned:
            self._state.clear()
            self._state.setVisible(False)
        else:
            self._state.setText("OFF")
            self._state.setStyleSheet(
                "background-color: #EFEEEA; color: #85847E; border: none; border-radius: 6px; "
                "padding: 2px 6px; font-size: 9px; font-weight: 700;"
            )
            self._state.setVisible(True)

        if assigned:
            browser_name = browser_label(shortcut.browser, shortcut.browser_path)
            status = "Enabled" if shortcut.enabled else "Disabled"
            self.setToolTip(f"{shortcut.name}\n{shortcut.url}\n{browser_name} · {status}")
            self.setAccessibleName(
                f"Numpad {shortcut.key}: {shortcut.name}, {browser_name}, {status.lower()}"
            )
        else:
            self.setToolTip("Not assigned. Click to set a website and browser.")
            self.setAccessibleName(f"Numpad {shortcut.key}: not assigned")

    def pulse(self) -> None:
        self.setProperty("flash", "true")
        self._repolish()
        self._pulse_timer.start(430)

    def _end_pulse(self) -> None:
        self.setProperty("flash", "false")
        self._repolish()

    def _repolish(self) -> None:
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        self.update()
