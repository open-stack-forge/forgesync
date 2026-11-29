from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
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


def icon_with_count(base: QIcon, count: int) -> QIcon:
    pixmap = base.pixmap(64, 64)
    if pixmap.isNull():
        pixmap = QPixmap(64, 64)
        pixmap.fill(QColor("#C65D2E"))
    if count <= 0:
        return QIcon(pixmap)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#B42318"))
    painter.drawEllipse(34, 2, 28, 28)
    painter.setPen(QColor("#FFFFFF"))
    font = QFont()
    font.setBold(True)
    font.setPixelSize(14)
    painter.setFont(font)
    label = "9+" if count > 9 else str(count)
    painter.drawText(34, 2, 28, 28, Qt.AlignmentFlag.AlignCenter, label)
    painter.end()
    return QIcon(pixmap)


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
