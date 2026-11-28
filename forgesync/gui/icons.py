from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStyle


def app_icon() -> QIcon:
    path = Path(__file__).resolve().parents[1] / "assets" / "forgesync.svg"
    if path.is_file():
        return QIcon(str(path))
    return QIcon()


def themed_icon(names: list[str], fallback: QStyle.StandardPixmap) -> QIcon:
    for name in names:
        icon = QIcon.fromTheme(name)
        if not icon.isNull():
            return icon
    app = QApplication.instance()
    if app is not None:
        return app.style().standardIcon(fallback)
    return QIcon()


def provider_icon(provider: str, drive_type: str = "") -> QIcon:
    if provider == "drive":
        return themed_icon(
            ["applications-internet", "web-browser"],
            QStyle.StandardPixmap.SP_DriveNetIcon,
        )
    if drive_type == "documentLibrary":
        return themed_icon(
            ["folder-remote", "network-server"],
            QStyle.StandardPixmap.SP_DriveNetIcon,
        )
    if drive_type == "business":
        return themed_icon(
            ["network-workgroup", "network-server"],
            QStyle.StandardPixmap.SP_ComputerIcon,
        )
    return themed_icon(
        ["user-home", "folder-home"],
        QStyle.StandardPixmap.SP_DirHomeIcon,
    )
