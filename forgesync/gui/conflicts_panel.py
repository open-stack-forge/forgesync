"""Per-account list of conflict copies and the actions that resolve them."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from forgesync.desktop_open import open_target
from forgesync.models import SyncAccount
from forgesync.resolve import (
    ConflictPair,
    ResolveError,
    apply_resolution,
    discover_conflicts,
    format_modified,
    format_size,
    plan_resolution,
    preview_file,
)


class ConflictsPanel(QWidget):
    resolved = Signal(str, str)
    failed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._account: SyncAccount | None = None
        self._pairs: list[ConflictPair] = []
        self.summary = QLabel("Choose an account to review conflict copies.")
        self.summary.setWordWrap(True)
        self.table = QTableWidget(0, 5)
        self.table.setObjectName("conflictsTable")
        self.table.setHorizontalHeaderLabels(["Path", "Local size", "Local modified", "Cloud size", "Cloud modified"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().hide()
        self.table.itemSelectionChanged.connect(self._show_preview)
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("conflictPreview")
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Select a conflict to preview both copies.")
        self.preview.setMaximumHeight(140)
        self.preview_images = QWidget()
        self.preview_images.setObjectName("conflictImagePreview")
        image_row = QHBoxLayout(self.preview_images)
        image_row.setContentsMargins(0, 0, 0, 0)
        self.local_image = QLabel()
        self.local_image.setObjectName("localConflictImage")
        self.local_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.local_image.setMinimumHeight(72)
        self.cloud_image = QLabel()
        self.cloud_image.setObjectName("cloudConflictImage")
        self.cloud_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cloud_image.setMinimumHeight(72)
        image_row.addWidget(self.local_image)
        image_row.addWidget(self.cloud_image)
        self.preview_images.hide()

        keep_local = QPushButton("Keep mine")
        keep_local.setObjectName("primary")
        keep_local.clicked.connect(lambda: self.resolve_selected("keep-local"))
        keep_cloud = QPushButton("Keep cloud")
        keep_cloud.clicked.connect(lambda: self.resolve_selected("keep-cloud"))
        keep_both = QPushButton("Keep both")
        keep_both.clicked.connect(lambda: self.resolve_selected("keep-both"))
        merge_text = QPushButton("Merge as text")
        merge_text.setObjectName("mergeText")
        merge_text.clicked.connect(lambda: self.resolve_selected("merge-text"))
        open_local = QPushButton("Open local")
        open_local.clicked.connect(lambda: self.open_selected("local"))
        open_cloud = QPushButton("Open cloud")
        open_cloud.clicked.connect(lambda: self.open_selected("cloud"))
        actions = QHBoxLayout()
        for button in (keep_local, keep_cloud, keep_both, merge_text, open_local, open_cloud):
            actions.addWidget(button)
        actions.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.preview_images)
        layout.addWidget(self.preview)
        layout.addLayout(actions)

    def set_account(self, account: SyncAccount | None) -> None:
        self._account = account
        self.refresh()

    def refresh(self) -> None:
        self.table.setRowCount(0)
        self._pairs = []
        self._clear_preview()
        if self._account is None:
            self.summary.setText("Choose an account to review conflict copies.")
            return
        root = Path(self._account.local_path)
        self._pairs = discover_conflicts(root)
        self.table.setRowCount(len(self._pairs))
        for row, pair in enumerate(self._pairs):
            values = [
                pair.original,
                format_size(pair.local.size) if pair.local else "missing",
                format_modified(pair.local.modified) if pair.local else "",
                format_size(pair.cloud.size) if pair.cloud else "missing",
                format_modified(pair.cloud.modified) if pair.cloud else "",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setData(Qt.ItemDataRole.UserRole, pair.original)
                self.table.setItem(row, column, item)
        count = len(self._pairs)
        noun = "conflict" if count == 1 else "conflicts"
        self.summary.setText(
            f"{count} {noun}. Keep mine or Keep cloud replaces the original file. "
            "Keep both restores your copy and renames the cloud copy with .kept-cloud. "
            "Merge as text writes both copies into the original with conflict markers."
        )

    def selected_pairs(self) -> list[ConflictPair]:
        rows = sorted({item.row() for item in self.table.selectedItems()})
        return [self._pairs[row] for row in rows if 0 <= row < len(self._pairs)]

    def resolve_selected(self, choice: str) -> None:
        if self._account is None:
            return
        pairs = self.selected_pairs()
        if not pairs:
            self.failed.emit("Select one or more conflicts first.")
            return
        root = Path(self._account.local_path)
        try:
            for pair in pairs:
                plan_resolution(pair, choice)
        except ResolveError as exc:
            self.failed.emit(str(exc))
            return
        done: list[str] = []
        for pair in pairs:
            try:
                apply_resolution(root, pair, choice)
            except ResolveError as exc:
                self.refresh()
                self.failed.emit(str(exc))
                return
            done.append(pair.original)
        self.refresh()
        for original in done:
            self.resolved.emit(self._account.id, original)

    def open_selected(self, side: str) -> None:
        if self._account is None:
            return
        pairs = self.selected_pairs()
        if not pairs:
            return
        copy = pairs[0].local if side == "local" else pairs[0].cloud
        if copy is None:
            self.failed.emit(f"The {side} copy is missing.")
            return
        open_target(str(Path(self._account.local_path) / copy.relative_path))

    def _clear_preview(self) -> None:
        self.preview.setPlainText("")
        self.local_image.clear()
        self.cloud_image.clear()
        self.preview_images.hide()

    def _show_preview(self) -> None:
        if self._account is None:
            return
        pairs = self.selected_pairs()
        if len(pairs) != 1:
            self._clear_preview()
            return
        root = Path(self._account.local_path)
        pair = pairs[0]
        chunks = [pair.original]
        show_images = False
        for label, copy, image in (("Local", pair.local, self.local_image), ("Cloud", pair.cloud, self.cloud_image)):
            image.clear()
            if copy is None:
                chunks.append(f"{label}: missing")
                continue
            path = root / copy.relative_path
            preview = preview_file(path)
            chunks.append(f"{label}: {preview.text}" if preview.text else f"{label}: no preview")
            if preview.kind == "image":
                pixmap = _thumbnail(path)
                if pixmap is not None:
                    image.setPixmap(pixmap)
                    show_images = True
        self.preview.setPlainText("\n\n".join(chunks))
        self.preview_images.setVisible(show_images)


def _thumbnail(path: Path) -> QPixmap | None:
    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return None
    return pixmap.scaled(
        280,
        140,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
