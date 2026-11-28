from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from forgesync.models import SyncAccount
from forgesync.selection import is_checked, is_explicit, with_check, with_uncheck


class FolderBrowser(QWidget):
    """Remote folder tree with checkboxes for selective sync."""

    selection_changed = Signal(bool, list)
    browse_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._account: SyncAccount | None = None
        self._loading = False
        self._selected: list[str] = []

        self.entire = QCheckBox("Sync the entire drive")
        self.entire.setObjectName("syncEntire")
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setObjectName("refreshFolders")
        self.hint = QLabel("Check the folders to include. A checked folder includes everything inside it.")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("selectionHint")
        self.tree = QTreeWidget()
        self.tree.setObjectName("remoteFolders")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)

        header = QHBoxLayout()
        header.addWidget(self.entire)
        header.addStretch(1)
        header.addWidget(self.refresh_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addLayout(header)
        layout.addWidget(self.hint)
        layout.addWidget(self.tree, 1)

        self.entire.toggled.connect(self._entire_toggled)
        self.refresh_button.clicked.connect(lambda: self.browse_requested.emit(""))
        self.tree.itemExpanded.connect(self._expanded)
        self.tree.itemChanged.connect(self._item_changed)

    def set_account(self, account: SyncAccount | None) -> None:
        self._account = account
        self._loading = True
        self.tree.clear()
        if account is None:
            self.entire.setChecked(False)
            self._selected = []
            self.entire.setEnabled(False)
            self.refresh_button.setEnabled(False)
            self._loading = False
            return
        self.entire.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self._selected = [] if account.sync_entire_drive else list(account.selected_paths)
        self.entire.setChecked(account.sync_entire_drive)
        self._apply_enabled()
        self._loading = False

    def set_children(self, path: str, names: list[str]) -> None:
        self._loading = True
        parent = self._find(path) if path else None
        if path and parent is None:
            self._loading = False
            return
        if parent is None:
            self.tree.clear()
        else:
            while parent.childCount():
                parent.removeChild(parent.child(0))
        for name in names:
            child_path = f"{path}/{name}" if path else name
            item = QTreeWidgetItem([name])
            item.setData(0, Qt.ItemDataRole.UserRole, child_path)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(
                0,
                Qt.CheckState.Checked
                if is_checked(self._selected, child_path, entire=self.entire.isChecked())
                else Qt.CheckState.Unchecked,
            )
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            if parent is None:
                self.tree.addTopLevelItem(item)
            else:
                parent.addChild(item)
        self._apply_enabled()
        self._loading = False

    def set_message(self, text: str) -> None:
        self.hint.setText(text)

    def _find(self, path: str) -> QTreeWidgetItem | None:
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop(0)
            if item.data(0, Qt.ItemDataRole.UserRole) == path:
                return item
            stack.extend(item.child(i) for i in range(item.childCount()))
        return None

    def _expanded(self, item: QTreeWidgetItem) -> None:
        if item.childCount() == 0:
            path = item.data(0, Qt.ItemDataRole.UserRole) or ""
            self.browse_requested.emit(path)

    def _entire_toggled(self, checked: bool) -> None:
        if self._loading:
            self._apply_enabled()
            return
        if checked:
            self._selected = []
        self._apply_enabled()
        self._sync_checks()
        self.selection_changed.emit(checked, list(self._selected))

    def _item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._loading or self.entire.isChecked():
            return
        path = item.data(0, Qt.ItemDataRole.UserRole)
        if not path:
            return
        checked = item.checkState(0) == Qt.CheckState.Checked
        if checked:
            self._selected = with_check(self._selected, path)
        else:
            self._selected = with_uncheck(self._selected, path)
        self._apply_enabled()
        self._sync_checks()
        self.selection_changed.emit(False, list(self._selected))

    def _sync_checks(self) -> None:
        self._loading = True
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop(0)
            path = item.data(0, Qt.ItemDataRole.UserRole)
            state = (
                Qt.CheckState.Checked
                if is_checked(self._selected, path, entire=self.entire.isChecked())
                else Qt.CheckState.Unchecked
            )
            if item.checkState(0) != state:
                item.setCheckState(0, state)
            stack.extend(item.child(i) for i in range(item.childCount()))
        self._loading = False

    def _apply_enabled(self) -> None:
        entire = self.entire.isChecked()
        self.tree.setEnabled(not entire)
        if entire:
            self.hint.setText("The whole drive is included. Turn this off to choose folders.")
        elif not self._selected:
            self.hint.setText("Check the folders to include. A checked folder includes everything inside it.")
        else:
            self.hint.setText("Checked folders, and everything inside them, are included.")
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop(0)
            path = item.data(0, Qt.ItemDataRole.UserRole) or ""
            covered = (not entire) and any(
                is_explicit(self._selected, parent) and parent != path and path.startswith(parent + "/")
                for parent in self._selected
            )
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if not covered and not entire:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
            item.setFlags(flags)
            stack.extend(item.child(i) for i in range(item.childCount()))
