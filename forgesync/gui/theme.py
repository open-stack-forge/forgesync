"""Light and dark styles for ForgeSync.

The stylesheets are original. Qt Fusion plus this QSS is enough; no extra theme
package is required, which keeps the MIT licence straightforward.
"""

from __future__ import annotations

import os

LIGHT = {
    "window": "#F3F5F8",
    "sidebar": "#FFFFFF",
    "card": "#FFFFFF",
    "text": "#1B2430",
    "muted": "#66758A",
    "border": "#E4E8EE",
    "primary": "#C65D2E",
    "primary_hover": "#A84B22",
    "primary_disabled": "#E7C3B3",
    "on_primary": "#FFFFFF",
    "selection": "#FFF1E8",
    "input": "#FFFFFF",
    "banner_bg": "#FFF4E5",
    "banner_fg": "#6B4A16",
    "ok_bg": "#E7F6EE",
    "ok_fg": "#0E7A45",
    "run_bg": "#E7F0FA",
    "run_fg": "#1D5F99",
    "warn_bg": "#FFF4DE",
    "warn_fg": "#8A5A00",
    "err_bg": "#FDECEA",
    "err_fg": "#B42318",
    "idle_bg": "#EEF1F5",
    "idle_fg": "#526173",
    "menu": "#FFFFFF",
}

DARK = {
    "window": "#12141A",
    "sidebar": "#1A1D24",
    "card": "#22262F",
    "text": "#F4F6F8",
    "muted": "#A8B1BE",
    "border": "#343A46",
    "primary": "#E08A45",
    "primary_hover": "#F0A36A",
    "primary_disabled": "#6A4A34",
    "on_primary": "#1B120C",
    "selection": "#3A2A22",
    "input": "#1A1D24",
    "banner_bg": "#3A2E1C",
    "banner_fg": "#F6E3C0",
    "ok_bg": "#163528",
    "ok_fg": "#8EE0B5",
    "run_bg": "#1A2C40",
    "run_fg": "#A9CEF2",
    "warn_bg": "#3A2E16",
    "warn_fg": "#F3D48A",
    "err_bg": "#3A1E1C",
    "err_fg": "#F5B2AA",
    "idle_bg": "#2A303A",
    "idle_fg": "#C5CED8",
    "menu": "#22262F",
}


def resolve_theme(preference: str, *, system_dark: bool) -> str:
    if preference == "dark":
        return "dark"
    if preference == "light":
        return "light"
    return "dark" if system_dark else "light"


def session_bus_available() -> bool:
    """True when a session bus is present so Qt can talk to desktop portals."""

    return bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS"))


def system_is_dark() -> bool:
    if not session_bus_available():
        return False
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
    except Exception:
        return False
    app = QGuiApplication.instance()
    if app is None:
        return False
    try:
        hints = app.styleHints()
        scheme = hints.colorScheme()
        return scheme == Qt.ColorScheme.Dark
    except Exception:
        return False


def stylesheet_for(mode: str) -> str:
    palette = DARK if mode == "dark" else LIGHT
    return _stylesheet(palette)


def apply_application_theme(app, preference: str) -> str:
    mode = resolve_theme(preference, system_dark=system_is_dark())
    app.setStyleSheet(stylesheet_for(mode))
    return mode


def _stylesheet(p: dict[str, str]) -> str:
    return f"""
QMainWindow, QDialog {{
    background: {p["window"]};
    color: {p["text"]};
    font-size: 13px;
}}
QWidget {{
    color: {p["text"]};
}}
QFrame#sidebar {{
    background: {p["sidebar"]};
    border-right: 1px solid {p["border"]};
}}
QLabel#brand {{
    font-size: 20px;
    font-weight: 700;
    color: {p["text"]};
}}
QLabel#brandSub {{
    color: {p["muted"]};
    font-size: 12px;
}}
QLabel#accountTitle {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel#accountSubtitle, QLabel#cardMeta, QLabel#activityTime {{
    color: {p["muted"]};
    font-size: 12px;
}}
QLabel#activityTitle {{
    font-size: 14px;
    font-weight: 700;
}}
QFrame#activityPane, QFrame#contentCard {{
    background: {p["card"]};
    border: 1px solid {p["border"]};
    border-radius: 16px;
}}
QLabel#banner {{
    background: {p["banner_bg"]};
    color: {p["banner_fg"]};
    border-radius: 12px;
    padding: 10px 14px;
}}
QListWidget#accounts, QListWidget#activityFeed {{
    background: transparent;
    border: none;
    outline: none;
}}
QListWidget#accounts::item, QListWidget#activityFeed::item {{
    background: transparent;
    border: none;
    padding: 2px;
}}
QWidget#accountCard {{
    background: transparent;
    border-radius: 12px;
}}
QWidget#accountCard[selected="yes"] {{
    background: {p["selection"]};
}}
QLabel#cardName, QLabel#activityMessage {{
    font-size: 13px;
    font-weight: 600;
}}
QLabel#statusPill, QLabel#activityMark {{
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 700;
    background: {p["idle_bg"]};
    color: {p["idle_fg"]};
}}
QLabel#statusPill[kind="ok"], QLabel#activityMark[kind="success"] {{
    background: {p["ok_bg"]};
    color: {p["ok_fg"]};
}}
QLabel#statusPill[kind="running"], QLabel#activityMark[kind="info"] {{
    background: {p["run_bg"]};
    color: {p["run_fg"]};
}}
QLabel#statusPill[kind="paused"], QLabel#statusPill[kind="never"], QLabel#statusPill[kind="idle"] {{
    background: {p["idle_bg"]};
    color: {p["idle_fg"]};
}}
QLabel#statusPill[kind="conflict"], QLabel#statusPill[kind="needs_resync"], QLabel#activityMark[kind="warning"], QLabel#activityMark[kind="conflict"] {{
    background: {p["warn_bg"]};
    color: {p["warn_fg"]};
}}
QLabel#statusPill[kind="error"], QLabel#activityMark[kind="error"] {{
    background: {p["err_bg"]};
    color: {p["err_fg"]};
}}
QLabel#conflictBadge {{
    background: {p["err_bg"]};
    color: {p["err_fg"]};
    border-radius: 9px;
    padding: 1px 6px;
    font-size: 11px;
    font-weight: 700;
    min-width: 14px;
}}
QPushButton {{
    background: {p["card"]};
    color: {p["text"]};
    border: 1px solid {p["border"]};
    border-radius: 10px;
    padding: 8px 14px;
}}
QPushButton:hover {{
    border-color: {p["primary"]};
}}
QPushButton#primary {{
    background: {p["primary"]};
    color: {p["on_primary"]};
    border: none;
    font-weight: 700;
}}
QPushButton#primary:hover {{
    background: {p["primary_hover"]};
}}
QPushButton#primary:disabled {{
    background: {p["primary_disabled"]};
}}
QToolButton#themeToggle {{
    background: {p["card"]};
    color: {p["text"]};
    border: 1px solid {p["border"]};
    border-radius: 18px;
    padding: 6px 12px;
    font-size: 16px;
}}
QToolButton#themeToggle::menu-indicator {{
    image: none;
    width: 0;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p["input"]};
    color: {p["text"]};
    border: 1px solid {p["border"]};
    border-radius: 8px;
    padding: 6px 8px;
    selection-background-color: {p["selection"]};
}}
QTabWidget::pane {{
    border: none;
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {p["muted"]};
    padding: 8px 14px;
    margin-right: 4px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{
    color: {p["text"]};
    font-weight: 700;
    border-bottom: 2px solid {p["primary"]};
}}
QTreeWidget, QTreeView {{
    background: {p["input"]};
    color: {p["text"]};
    border: 1px solid {p["border"]};
    border-radius: 12px;
    padding: 4px;
}}
QHeaderView::section {{
    background: {p["card"]};
    color: {p["muted"]};
    border: none;
}}
QMenu {{
    background: {p["menu"]};
    color: {p["text"]};
    border: 1px solid {p["border"]};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 6px 16px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {p["selection"]};
}}
QStatusBar {{
    background: {p["window"]};
    color: {p["muted"]};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px;
}}
QScrollBar::handle:vertical {{
    background: {p["border"]};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0;
}}
"""


# Kept so older imports keep working. The window applies light or dark explicitly.
STYLESHEET = stylesheet_for("light")
