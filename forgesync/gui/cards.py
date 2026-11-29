from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from forgesync.models import SyncAccount
from forgesync.present import activity_mark, provider_label, status_label


def avatar_pixmap(letter: str, color: str, size: int = 36) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(0, 0, size - 1, size - 1)
    painter.setPen(QColor("#FFFFFF"))
    font = QFont()
    font.setBold(True)
    font.setPixelSize(int(size * 0.42))
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, (letter or "?").upper()[:1])
    painter.end()
    return pixmap


def avatar_color(account: SyncAccount) -> str:
    if account.provider == "drive":
        return "#C65D2E"
    if account.drive_type == "documentLibrary":
        return "#2F6F6A"
    if account.drive_type == "business":
        return "#2E5F8A"
    return "#5C6B8A"


def pill_kind(account: SyncAccount) -> str:
    if account.paused:
        return "paused"
    return account.last_status or "idle"


class AccountCard(QWidget):
    def __init__(self, account: SyncAccount, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("accountCard")
        self.setProperty("selected", "no")
        avatar = QLabel()
        avatar.setPixmap(avatar_pixmap(account.name[:1], avatar_color(account)))
        avatar.setFixedSize(36, 36)
        name = QLabel(account.name)
        name.setObjectName("cardName")
        meta = QLabel(provider_label(account))
        meta.setObjectName("cardMeta")
        self.pill = QLabel(status_label(account))
        self.pill.setObjectName("statusPill")
        self.pill.setProperty("kind", pill_kind(account))
        self.badge = QLabel("")
        self.badge.setObjectName("conflictBadge")
        self.badge.hide()
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(name)
        text.addWidget(meta)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)
        row.addWidget(avatar)
        row.addLayout(text, 1)
        row.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignTop)

    def set_conflict_count(self, count: int) -> None:
        if count > 0:
            self.badge.setText(str(count))
            self.badge.show()
        else:
            self.badge.hide()

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "yes" if selected else "no")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class ActivityRow(QWidget):
    def __init__(self, level: str, when: str, message: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark = QLabel(activity_mark(level))
        mark.setObjectName("activityMark")
        mark.setProperty("kind", level)
        clock = QLabel(when)
        clock.setObjectName("activityTime")
        clock.setFixedWidth(72)
        body = QLabel(message)
        body.setObjectName("activityMessage")
        body.setWordWrap(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(8)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(clock, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(body, 1)
