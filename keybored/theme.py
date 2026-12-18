"""Colors, small visual helpers, and the application stylesheet."""

from __future__ import annotations

import hashlib
from urllib.parse import urlsplit

from .config import Shortcut
from .resources import assets_dir

BG = "#F3F3F0"
CARD = "#FFFFFF"
TEXT = "#1C1C1A"
MUTED = "#76756F"
FAINT = "#9B9A94"
BORDER = "#E6E5DF"
FIELD = "#FAFAF8"
DARK = "#1F1F1D"
DARK_HOVER = "#343431"
GREEN = "#238A59"
GREEN_BG = "#EAF6EE"
AMBER = "#A66A1E"
AMBER_BG = "#FBF2E6"
RED = "#B33A3A"
RED_BG = "#FCECEC"
BLUE = "#2F638F"
BLUE_BG = "#ECF3F9"

BROWSER_COLORS: dict[str, str] = {
    "default": "#8C8B85",
    "chrome": "#D99A2B",
    "edge": "#2D8FBF",
    "firefox": "#E0692F",
    "brave": "#D65A31",
    "opera": "#C53232",
    "vivaldi": "#C4383D",
    "custom": "#6B7E9D",
}

_BROWSER_SHORT: dict[str, str] = {
    "default": "Default browser",
    "chrome": "Chrome",
    "edge": "Edge",
    "firefox": "Firefox",
    "brave": "Brave",
    "opera": "Opera",
    "vivaldi": "Vivaldi",
}

_SITE_COLORS: tuple[tuple[str, str, str, str], ...] = (
    ("reddit.com", "R", "#FFF0E6", "#C94B0C"),
    ("redd.it", "R", "#FFF0E6", "#C94B0C"),
    ("chatgpt.com", "C", "#E8F4ED", "#1D7A53"),
    ("openai.com", "C", "#E8F4ED", "#1D7A53"),
    ("github.com", "G", "#EEEDEA", "#222220"),
    ("youtube.com", "Y", "#FCECEC", "#C42B2B"),
    ("youtu.be", "Y", "#FCECEC", "#C42B2B"),
    ("netflix.com", "N", "#FCECEC", "#B32626"),
    ("instagram.com", "I", "#F7ECF6", "#A23B96"),
    ("spotify.com", "S", "#E9F6ED", "#1E8C50"),
    ("mail.google.com", "M", "#FCECEC", "#C23A35"),
)

_GENERIC_BADGES: tuple[tuple[str, str], ...] = (
    ("#EEF1F5", "#4D6580"),
    ("#F2EEF6", "#765A92"),
    ("#EEF4EF", "#4D7A5B"),
    ("#F7F0E8", "#936237"),
    ("#EDF3F4", "#477880"),
    ("#F5EEEE", "#935858"),
)


def browser_short_label(browser_id: str, browser_path: str = "") -> str:
    if browser_id in _BROWSER_SHORT:
        return _BROWSER_SHORT[browser_id]
    if browser_id == "custom" and browser_path:
        stem = browser_path.replace("\\", "/").rsplit("/", 1)[-1]
        stem = stem.rsplit(".", 1)[0] if "." in stem else stem
        return stem or "Custom browser"
    return "Custom browser"


def browser_color(browser_id: str) -> str:
    return BROWSER_COLORS.get(browser_id, BROWSER_COLORS["custom"])


def site_badge(shortcut: Shortcut) -> tuple[str, str, str]:
    """Return (letters, background, foreground) for a shortcut's local badge."""
    if not shortcut.assigned:
        return "–", "#F0EFEA", "#96958F"
    host = (urlsplit(shortcut.url).hostname or "").lower()
    for domain, letters, bg, fg in _SITE_COLORS:
        if host == domain or host.endswith("." + domain):
            return letters, bg, fg
    label = shortcut.name.strip() or host
    letters = next((ch.upper() for ch in label if ch.isalnum()), "•")
    digest = hashlib.sha1(host.encode("utf-8")).digest()[0]
    bg, fg = _GENERIC_BADGES[digest % len(_GENERIC_BADGES)]
    return letters, bg, fg


def build_stylesheet() -> str:
    arrow = (assets_dir() / "chevron-down.png").as_posix()
    return f"""
    * {{
        font-family: "Segoe UI Variable Text", "Segoe UI", "Arial";
        color: {TEXT};
    }}
    QMainWindow, QWidget#root {{
        background-color: {BG};
    }}
    QToolTip {{
        background-color: {DARK};
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        padding: 5px 8px;
        font-size: 12px;
    }}
    QLabel#appTitle {{
        font-size: 26px;
        font-weight: 700;
        color: {TEXT};
    }}
    QLabel#appSubtitle {{
        font-size: 13px;
        color: {MUTED};
    }}
    QLabel#sectionTitle {{
        font-size: 18px;
        font-weight: 600;
        color: {TEXT};
    }}
    QLabel#sectionSubtitle {{
        font-size: 12px;
        color: {MUTED};
    }}
    QLabel#panelTitle {{
        font-size: 21px;
        font-weight: 650;
        color: {TEXT};
    }}
    QLabel#fieldLabel {{
        font-size: 11px;
        font-weight: 650;
        color: {MUTED};
    }}
    QLabel#rowTitle {{
        font-size: 13px;
        font-weight: 600;
        color: {TEXT};
    }}
    QLabel#rowHint {{
        font-size: 11px;
        color: {MUTED};
    }}
    QLabel#hintChip {{
        background-color: #F1F0EC;
        color: {MUTED};
        border-radius: 10px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#keyNumber {{
        border-radius: 9px;
        font-size: 13px;
        font-weight: 700;
    }}
    QLabel#keyName {{
        font-size: 16px;
        font-weight: 650;
        color: {TEXT};
    }}
    QLabel#browserTag {{
        font-size: 11px;
        font-weight: 500;
        color: {MUTED};
    }}
    QLabel#summaryLabel {{
        font-size: 11px;
        color: {MUTED};
    }}

    QFrame#card {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 22px;
    }}
    QFrame#startupStrip {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 18px;
    }}
    QFrame#startupStrip QLabel {{
        background: transparent;
        border: none;
    }}

    QPushButton#keyCard {{
        background-color: #FAFAF8;
        border: 1px solid {BORDER};
        border-radius: 16px;
        padding: 0;
        text-align: left;
    }}
    QPushButton#keyCard:hover {{
        background-color: #FFFFFF;
        border-color: #C6C5BE;
    }}
    QPushButton#keyCard:pressed {{
        background-color: #F3F3EF;
    }}
    QPushButton#keyCard:checked {{
        background-color: #FFFFFF;
        border: 1.5px solid {DARK};
    }}
    QPushButton#keyCard[flash="true"] {{
        background-color: #ECF7F0;
        border: 1.5px solid #74BC96;
    }}

    QLineEdit#field {{
        background-color: {FIELD};
        border: 1px solid #DEDDD7;
        border-radius: 11px;
        padding: 0 12px;
        min-height: 38px;
        max-height: 38px;
        font-size: 13px;
        selection-background-color: {DARK};
        selection-color: #FFFFFF;
    }}
    QLineEdit#field:hover {{
        border-color: #C7C6BF;
        background-color: #FFFFFF;
    }}
    QLineEdit#field:focus {{
        border: 1px solid {DARK};
        background-color: #FFFFFF;
    }}
    QComboBox#browserCombo {{
        background-color: {FIELD};
        border: 1px solid #DEDDD7;
        border-radius: 11px;
        padding: 0 34px 0 12px;
        min-height: 38px;
        max-height: 38px;
        font-size: 13px;
    }}
    QComboBox#browserCombo:hover {{
        border-color: #C7C6BF;
        background-color: #FFFFFF;
    }}
    QComboBox#browserCombo:focus, QComboBox#browserCombo:on {{
        border: 1px solid {DARK};
        background-color: #FFFFFF;
    }}
    QComboBox#browserCombo::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: 32px;
        border: none;
        background: transparent;
    }}
    QComboBox#browserCombo::down-arrow {{
        image: url({arrow});
        width: 14px;
        height: 14px;
    }}
    QComboBox#browserCombo QAbstractItemView {{
        background-color: #FFFFFF;
        border: 1px solid #D9D8D2;
        border-radius: 10px;
        padding: 5px;
        outline: 0;
        selection-background-color: #F0F0EC;
        selection-color: {TEXT};
    }}
    QComboBox#browserCombo QAbstractItemView::item {{
        min-height: 30px;
        padding: 2px 8px;
        border-radius: 6px;
    }}

    QPushButton#primaryButton {{
        background-color: {DARK};
        color: #FFFFFF;
        border: none;
        border-radius: 11px;
        padding: 10px 18px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#primaryButton:hover {{
        background-color: {DARK_HOVER};
    }}
    QPushButton#primaryButton:pressed {{
        background-color: #000000;
    }}
    QPushButton#secondaryButton {{
        background-color: #FFFFFF;
        color: {TEXT};
        border: 1px solid #DCDBD5;
        border-radius: 11px;
        padding: 10px 18px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#secondaryButton:hover {{
        background-color: #F6F6F3;
        border-color: #C7C6BF;
    }}
    QPushButton#secondaryButton:pressed {{
        background-color: #EEEEEA;
    }}
    QPushButton#secondaryButton:disabled, QPushButton#primaryButton:disabled {{
        background-color: #EFEEEA;
        color: #A4A39D;
        border-color: #E7E6E1;
    }}
    QPushButton#pauseButton {{
        background-color: #FFFFFF;
        color: {TEXT};
        border: 1px solid #DDDCD6;
        border-radius: 14px;
        padding: 7px 14px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#pauseButton:hover {{
        background-color: #F8F8F5;
        border-color: #C7C6BF;
    }}
    QPushButton#pauseButton:pressed {{
        background-color: #EFEFEA;
    }}
    QPushButton#pauseButton:disabled {{
        color: #A4A39D;
        background-color: #F0EFEC;
    }}

    QMenu {{
        background-color: #FFFFFF;
        border: 1px solid #DAD9D3;
        border-radius: 10px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 8px 26px 8px 12px;
        border-radius: 6px;
        font-size: 12px;
        color: {TEXT};
    }}
    QMenu::item:selected {{
        background-color: #F1F1ED;
    }}
    QMenu::item:disabled {{
        color: #A4A39D;
    }}
    QMenu::separator {{
        height: 1px;
        background-color: #ECEBE6;
        margin: 5px 6px;
    }}
    QMenu::indicator {{
        width: 14px;
        height: 14px;
        left: 7px;
    }}
    """
