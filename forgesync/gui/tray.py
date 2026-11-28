from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from forgesync.gui.icons import app_icon
from forgesync.tray_menu import TrayNode, tray_menu_spec


def build_qmenu(spec: list[TrayNode], callbacks: dict, parent=None) -> QMenu:
    menu = QMenu(parent)
    _fill_menu(menu, spec, callbacks)
    return menu


def _fill_menu(menu: QMenu, spec: list[TrayNode], callbacks: dict) -> None:
    for node in spec:
        if node.kind == "separator":
            menu.addSeparator()
            continue
        if node.kind == "menu":
            child = menu.addMenu(node.text)
            _fill_menu(child, node.children, callbacks)
            continue
        action = QAction(node.text, menu)
        action.setEnabled(node.enabled)
        action.setData(node.id)
        if node.enabled and node.id in callbacks:
            action.triggered.connect(callbacks[node.id])
        elif node.enabled and node.id.startswith("open:"):
            account_id = node.id.split(":", 1)[1]
            action.triggered.connect(lambda _checked=False, aid=account_id: callbacks["open"](aid))
        menu.addAction(action)


class TrayIcon(QSystemTrayIcon):
    def __init__(self, parent=None) -> None:
        super().__init__(app_icon(), parent)
        self.setToolTip("ForgeSync")
        self.menu = QMenu()
        self.setContextMenu(self.menu)

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def rebuild(self, *, status: str, paused: bool, recent: list[str], accounts: list[tuple[str, str]], callbacks: dict) -> None:
        spec = tray_menu_spec(status, paused, recent, accounts)
        replacement = build_qmenu(spec, callbacks)
        self.menu = replacement
        self.setContextMenu(self.menu)
        self.setToolTip(f"ForgeSync — {status}")
