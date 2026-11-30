from __future__ import annotations

import shutil
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QSize, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from forgesync.activity import format_activity, read_activity
from forgesync.autostart import apply_autostart
from forgesync.controller import SyncController
from forgesync.filters import filter_lines, filters_digest
from forgesync.gui.add_account import AddAccountDialog
from forgesync.gui.errors import guarded, show_exception
from forgesync.desktop_open import open_target
from forgesync.gui.cards import AccountCard, ActivityRow
from forgesync.gui.conflicts_panel import ConflictsPanel
from forgesync.gui.folder_browser import FolderBrowser
from forgesync.gui.icons import app_icon, icon_with_count
from forgesync.gui.jobs import CapturedRun, ProcessRunner
from forgesync.gui.preferences import PreferencesDialog
from forgesync.gui.theme import apply_application_theme, session_bus_available
from forgesync.gui.tray import TrayIcon
from forgesync.instant import Debouncer
from forgesync.install_hint import rclone_guidance, read_os_release
from forgesync.localwatch import FolderWatch
from forgesync.models import ConfigError, normalize_local_path, normalize_name
from forgesync.present import account_subtitle, describe_status, next_sync_phrase, provider_label, relative_time
from forgesync.resolve import discover_conflicts
from forgesync.rclone_cmd import build_config_delete, build_lsf_command, build_version_command, find_rclone, parse_lsf_dirs
from forgesync.schedule import parse_iso


class MainWindow(QMainWindow):
    def __init__(self, store, *, enable_tray: bool = True, probe_rclone: bool = True, assume_rclone: bool = False) -> None:
        super().__init__()
        self.store = store
        self.setWindowTitle("ForgeSync")
        self.setWindowIcon(app_icon())
        self.resize(1120, 740)
        self._quitting = False
        self._resolved_theme = "light"
        self._filling = False
        self._jobs: list[CapturedRun] = []
        self._lsf: CapturedRun | None = None
        self._add_dialog: AddAccountDialog | None = None
        self.rclone_bin: str | None = None

        self.runner = ProcessRunner(self)
        self.controller = SyncController(store, self.runner)
        self.controller.subscribe(self._on_controller_event)
        if assume_rclone:
            self.rclone_bin = find_rclone(store.settings.rclone_path) or "/usr/bin/rclone"
            self.controller.rclone_override = self.rclone_bin
        else:
            self.controller.rclone_override = ""

        self.banner = QLabel("")
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.hide()

        self.account_list = QListWidget()
        self.account_list.setObjectName("accounts")
        self.account_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.account_list.setSpacing(4)
        self.account_list.currentItemChanged.connect(lambda *_: self._show_selected())
        add_button = QPushButton("Add account")
        add_button.setObjectName("addAccountButton")
        add_button.clicked.connect(self._open_add_account_clicked)
        prefs_button = QPushButton("Preferences")
        prefs_button.clicked.connect(self.open_preferences)

        brand = QLabel("ForgeSync")
        brand.setObjectName("brand")
        brand_sub = QLabel("Folder sync")
        brand_sub.setObjectName("brandSub")
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(280)
        sidebar.setMaximumWidth(340)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 18, 16, 16)
        side_layout.setSpacing(8)
        side_layout.addWidget(brand)
        side_layout.addWidget(brand_sub)
        side_layout.addSpacing(8)
        side_layout.addWidget(self.account_list, 1)
        side_layout.addWidget(add_button)
        side_layout.addWidget(prefs_button)

        self.account_title = QLabel("No account yet")
        self.account_title.setObjectName("accountTitle")
        self.account_subtitle = QLabel("Add an account to choose a local folder.")
        self.account_subtitle.setObjectName("accountSubtitle")
        self.sync_button = QPushButton("Sync now")
        self.sync_button.setObjectName("primary")
        self.sync_button.clicked.connect(self.sync_selected)
        self.sync_all_button = QPushButton("Sync all")
        self.sync_all_button.clicked.connect(self.sync_all)
        self.pause_button = QPushButton("Pause syncing")
        self.pause_button.clicked.connect(self.toggle_pause)
        self.theme_button = QToolButton()
        self.theme_button.setObjectName("themeToggle")
        self.theme_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.theme_button.setToolTip("Theme")
        theme_menu = QMenu(self.theme_button)
        theme_menu.addAction("Light", lambda: self.set_theme_preference("light"))
        theme_menu.addAction("Dark", lambda: self.set_theme_preference("dark"))
        theme_menu.addAction("Follow system", lambda: self.set_theme_preference("system"))
        self.theme_button.setMenu(theme_menu)
        header = QHBoxLayout()
        header.setSpacing(8)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(self.account_title)
        titles.addWidget(self.account_subtitle)
        header.addLayout(titles, 1)
        header.addWidget(self.theme_button)
        header.addWidget(self.sync_button)
        header.addWidget(self.sync_all_button)
        header.addWidget(self.pause_button)

        self.browser = FolderBrowser()
        self.browser.selection_changed.connect(self._selection_changed)
        self.browser.browse_requested.connect(self._browse_remote)
        self._settings_tab = self._build_settings_tab()
        self.conflicts_panel = ConflictsPanel()
        self.conflicts_panel.resolved.connect(self._conflict_resolved)
        self.conflicts_panel.failed.connect(self._conflict_failed)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("accountTabs")
        self.tabs.addTab(self.browser, "Folders")
        self.tabs.addTab(self._settings_tab, "Settings")
        self.tabs.addTab(self.conflicts_panel, "Conflicts")

        self.activity_title = QLabel("Recent activity")
        self.activity_title.setObjectName("activityTitle")
        self.activity_list = QListWidget()
        self.activity_list.setObjectName("activityFeed")
        self.activity_list.setFrameShape(QFrame.Shape.NoFrame)
        self.activity_list.setSpacing(2)
        self.conflict_line = QLabel("")
        self.conflict_line.setWordWrap(True)
        dismiss = QPushButton("Dismiss conflicts for this account")
        dismiss.clicked.connect(self._dismiss_conflicts)
        activity = QFrame()
        activity.setObjectName("activityPane")
        activity_layout = QVBoxLayout(activity)
        activity_layout.setContentsMargins(14, 12, 14, 12)
        activity_layout.addWidget(self.activity_title)
        activity_layout.addWidget(self.activity_list, 1)
        activity_layout.addWidget(self.conflict_line)
        activity_layout.addWidget(dismiss)
        activity.setMinimumHeight(190)

        content = QFrame()
        content.setObjectName("contentCard")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 4, 8, 8)
        content_layout.addWidget(self.tabs)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 16, 16, 12)
        right_layout.setSpacing(12)
        right_layout.addLayout(header)
        right_layout.addWidget(content, 1)
        right_layout.addWidget(activity)

        splitter = QSplitter()
        splitter.addWidget(sidebar)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.banner)
        outer.addWidget(splitter, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Idle")

        self.tray: TrayIcon | None = None
        self.tray_available = bool(enable_tray and TrayIcon.available())
        if self.tray_available:
            self.tray = TrayIcon(self)
            self.tray.activated.connect(self._tray_activated)
            self.tray.show()

        self._timer = QTimer(self)
        self._timer.setInterval(10_000)
        self._timer.timeout.connect(self.controller.tick)
        self._timer.start()

        self._debouncer = Debouncer(self.store.settings.local_debounce_seconds)
        self._watch_hub = _WatchHub(self)
        self._watch_hub.changed.connect(self._queue_watch_event)
        self._folder_watch = FolderWatch(lambda account_id, path: self._watch_hub.changed.emit(account_id, path))
        self._pending_watch: list[tuple[str, str]] = []
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setInterval(400)
        self._debounce_timer.timeout.connect(self._drain_local_changes)
        self._debounce_timer.start()

        self.reload_accounts()
        self.refresh_activity()
        self.refresh_status()
        self.apply_theme()
        if self.store.settings.launch_at_login:
            apply_autostart(True)
        if probe_rclone and not assume_rclone:
            self.probe_rclone()
        elif assume_rclone:
            self.banner.hide()

    def probe_rclone(self) -> None:
        from forgesync.rclone_lib import available as librclone_available

        found = find_rclone(self.store.settings.rclone_path)
        if found is None and librclone_available():
            self.rclone_bin = "librclone"
            self.controller.rclone_override = "librclone"
            self.banner.hide()
            self.refresh_status()
            return
        guidance = rclone_guidance(found=found is not None, os_release=read_os_release())
        if found is None:
            self.rclone_bin = None
            self.controller.rclone_override = ""
            self._show_banner(guidance)
            self.refresh_status()
            return
        job = CapturedRun(build_version_command(found), self)
        self._jobs.append(job)
        job.done.connect(lambda code, out, err, path=found: self._version_ready(path, out + "\n" + err))
        job.start()

    def _version_ready(self, path: str, text: str) -> None:
        guidance = rclone_guidance(found=True, version_text=text, os_release=read_os_release())
        if guidance:
            self.rclone_bin = None
            self.controller.rclone_override = ""
            self._show_banner(guidance)
        else:
            self.rclone_bin = path
            self.controller.rclone_override = path
            self.banner.hide()
        self.refresh_status()

    def _show_banner(self, text: str) -> None:
        self.banner.setText(text)
        self.banner.show()

    def reload_accounts(self, select_id: str | None = None) -> None:
        if select_id is None:
            current = self._selected_id()
            select_id = current
        self.account_list.blockSignals(True)
        self.account_list.clear()
        chosen = None
        for account in self.store.accounts:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, account.id)
            item.setSizeHint(QSize(1, 64))
            self.account_list.addItem(item)
            card = AccountCard(account)
            card.set_conflict_count(self._account_conflict_count(account))
            card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.account_list.setItemWidget(item, card)
            if account.id == select_id:
                chosen = item
        self.account_list.blockSignals(False)
        if chosen is not None:
            self.account_list.setCurrentItem(chosen)
        elif self.account_list.count():
            self.account_list.setCurrentRow(0)
        else:
            self._show_selected()
        self._mark_account_selection()
        self._sync_folder_watch()
        self.refresh_tray()

    def _selected_id(self) -> str | None:
        item = self.account_list.currentItem()
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def _selected_account(self):
        account_id = self._selected_id()
        if not account_id:
            return None
        return self.store.get_account(account_id)

    def _show_selected(self) -> None:
        account = self._selected_account()
        self._filling = True
        if account is None:
            self.account_title.setText("No account yet")
            self.account_subtitle.setText("Add an account to choose a local folder.")
            self.browser.set_account(None)
            self.conflicts_panel.set_account(None)
            self.name_edit.setText("")
            self.folder_edit.setText("")
            self.meta_label.setText("")
            self.account_pause.setChecked(False)
            self._filling = False
            self.refresh_activity()
            return
        self.account_title.setText(account.name)
        self.account_subtitle.setText(account_subtitle(account))
        self.name_edit.setText(account.name)
        self.folder_edit.setText(account.local_path)
        self.account_pause.setChecked(account.paused)
        self.meta_label.setText(self._meta_text(account))
        self.browser.set_account(account)
        self.conflicts_panel.set_account(account)
        self._filling = False
        self._mark_account_selection()
        self.refresh_activity()
        if self.rclone_bin and account.remote:
            self._browse_remote("")

    def _meta_text(self, account) -> str:
        lines = [provider_label(account), f"Local folder: {account.local_path}", f"rclone remote: {account.remote}"]
        if account.drive_type:
            lines.append(f"Drive type: {account.drive_type}")
        if account.drive_id:
            lines.append(f"Drive ID: {account.drive_id}")
        if account.site_name or account.site_url:
            lines.append(f"Site: {account.site_name} {account.site_url}".strip())
        if account.library_name:
            lines.append(f"Library: {account.library_name}")
        if account.needs_resync:
            lines.append("The next sync repairs the baseline. Where both copies differ, the newer file is kept.")
        if account.last_message:
            lines.append(account.last_message)
        return "\n".join(lines)

    def _build_settings_tab(self) -> QWidget:
        page = QWidget()
        self.name_edit = QLineEdit()
        self.folder_edit = QLineEdit()
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse_local)
        open_folder = QPushButton("Open local folder")
        open_folder.clicked.connect(self.open_selected_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse)
        folder_row.addWidget(open_folder)
        save = QPushButton("Save settings")
        save.setObjectName("primary")
        save.clicked.connect(self._save_account_settings)
        self.account_pause = QCheckBox("Pause this account")
        repair = QPushButton("Repair baseline")
        repair.clicked.connect(self.repair_selected)
        remove = QPushButton("Remove account")
        remove.clicked.connect(self.remove_selected)
        self.meta_label = QLabel("")
        self.meta_label.setWordWrap(True)
        self.meta_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form = QFormLayout(page)
        form.addRow("Name", self.name_edit)
        form.addRow("Local folder", folder_row)
        form.addRow("", self.account_pause)
        form.addRow("", save)
        form.addRow("", repair)
        form.addRow("", remove)
        form.addRow("Details", self.meta_label)
        return page

    def _browse_local(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        current = self.folder_edit.text()
        start = current if current and Path(current).exists() else str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Choose a local folder", start)
        if chosen:
            self.folder_edit.setText(chosen)

    def _save_account_settings(self) -> None:
        account = self._selected_account()
        if account is None or self._filling:
            return
        try:
            name = normalize_name(self.name_edit.text())
            folder = normalize_local_path(self.folder_edit.text())
        except ConfigError as exc:
            QMessageBox.warning(self, "Settings", str(exc))
            return
        if folder != account.local_path:
            account.local_path = folder
            account.bootstrapped = False
            account.needs_resync = True
            account.filters_hash = ""
            account.last_message = "Local folder changed. The next sync creates a new baseline."
        account.name = name
        account.paused = self.account_pause.isChecked()
        try:
            self.store.replace_account(account)
        except ConfigError as exc:
            QMessageBox.warning(self, "Settings", str(exc))
            return
        self.reload_accounts(account.id)

    def _selection_changed(self, entire: bool, paths: list[str]) -> None:
        if self._filling:
            return
        account = self._selected_account()
        if account is None:
            return
        lines = [] if entire else filter_lines(paths)
        digest = filters_digest(lines)
        account.sync_entire_drive = entire
        account.selected_paths = [] if entire else list(paths)
        if account.bootstrapped and digest != account.filters_hash:
            account.needs_resync = True
            account.last_message = "Folder selection changed. The next sync repairs the baseline."
        try:
            self.store.replace_account(account)
        except ConfigError as exc:
            self.browser.set_message(str(exc))
            return
        self.account_subtitle.setText(account_subtitle(account))
        self.meta_label.setText(self._meta_text(account))

    def _browse_remote(self, path: str) -> None:
        account = self._selected_account()
        if account is None or not self.rclone_bin:
            if account is not None and not self.rclone_bin:
                self.browser.set_message("Install rclone to load the remote folder list.")
            return
        argv = build_lsf_command(self.rclone_bin, account.remote, path)
        job = CapturedRun(argv, self)
        self._lsf = job
        self._jobs.append(job)
        job.done.connect(lambda code, out, err, folder=path: self._lsf_ready(folder, code, out, err))
        job.start()

    def _lsf_ready(self, path: str, code: int, out: str, err: str) -> None:
        if code != 0:
            self.browser.set_message(err.strip() or "The remote folder list could not be loaded.")
            return
        self.browser.set_children(path, parse_lsf_dirs(out))

    def sync_selected(self) -> None:
        account = self._selected_account()
        if account is None:
            return
        if self.store.settings.paused:
            QMessageBox.information(self, "ForgeSync", "Syncing is paused. Resume it before starting a sync.")
            return
        if not self.controller.request(account.id, reason="manual"):
            QMessageBox.information(self, "ForgeSync", "That account cannot sync right now.")

    def sync_all(self) -> None:
        if self.store.settings.paused:
            QMessageBox.information(self, "ForgeSync", "Syncing is paused. Resume it before starting a sync.")
            return
        self.controller.request_all()

    def repair_selected(self) -> None:
        account = self._selected_account()
        if account is None:
            return
        answer = QMessageBox.question(
            self,
            "Repair baseline",
            "This compares both sides and treats the run as a new baseline. "
            "Files that exist on only one side are copied. Where both copies differ, the newer file replaces the older one. "
            "Conflict renaming is not used during a repair.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.store.settings.paused:
            QMessageBox.information(self, "ForgeSync", "Syncing is paused. Resume it before repairing the baseline.")
            return
        if not account.armed:
            account.armed = True
            self.store.replace_account(account)
        if not self.controller.request(account.id, reason="repair"):
            QMessageBox.information(self, "ForgeSync", "That account cannot sync right now.")

    def toggle_pause(self) -> None:
        if self.store.settings.paused:
            self.controller.resume()
        else:
            self.controller.pause()
        self.refresh_status()

    def remove_selected(self) -> None:
        account = self._selected_account()
        if account is None:
            return
        answer = QMessageBox.question(
            self,
            "Remove account",
            "Remove this account from ForgeSync? Files already in the local folder stay where they are. "
            "The rclone remote for this account is deleted.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = self.store.remove_account(account.id)
        work = self.store.directory / "work" / removed.id
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        if self.rclone_bin:
            job = CapturedRun(build_config_delete(self.rclone_bin, removed.remote), self)
            self._jobs.append(job)
            job.start()
        self.reload_accounts()
        self.refresh_activity()

    def open_selected_folder(self) -> None:
        self.open_account_folder(self._selected_id())

    def open_account_folder(self, account_id: str | None) -> None:
        if not account_id:
            return
        account = self.store.get_account(account_id)
        if account is None:
            return
        path = Path(account.local_path)
        path.mkdir(parents=True, exist_ok=True)
        open_target(str(path))

    @guarded("Add account")
    def _open_add_account_clicked(self) -> None:
        self.open_add_account()

    def open_add_account(self) -> AddAccountDialog | None:
        try:
            if self._add_dialog is not None and self._add_dialog.isVisible():
                self._add_dialog.raise_()
                self._add_dialog.activateWindow()
                return self._add_dialog
            bin_path = None if self.rclone_bin == "librclone" else self.rclone_bin
            dialog = AddAccountDialog(self.store, bin_path, self)
            dialog.accounts_added.connect(self._accounts_added)
            dialog.finished.connect(self._add_dialog_finished)
            self._add_dialog = dialog
            dialog.show()
            return dialog
        except Exception as exc:
            show_exception(self, "Add account", exc)
            return self._add_dialog

    def _add_dialog_finished(self) -> None:
        if self._add_dialog is not None:
            self._add_dialog.stop_authorize()
        self._add_dialog = None

    def stop_authorize_children(self) -> None:
        if self._add_dialog is not None:
            self._add_dialog.stop_authorize()

    def _accounts_added(self, ids: list[str]) -> None:
        self.reload_accounts(ids[0] if ids else None)
        for account_id in ids:
            account = self.store.get_account(account_id)
            if account is not None and account.armed:
                self.controller.request(account_id, reason="manual")

    def open_preferences(self) -> None:
        dialog = PreferencesDialog(self.store, self)
        if dialog.exec():
            self._debouncer.delay = self.store.settings.local_debounce_seconds
            self.apply_theme()
            self._sync_folder_watch()
            self.probe_rclone()
            self.refresh_status()

    def refresh_activity(self) -> None:
        from datetime import datetime, timezone

        events = read_activity(self.store.directory, limit=80)
        now = datetime.now(timezone.utc)
        self.activity_list.clear()
        for event in reversed(events):
            level = str(event.get("level") or "info")
            try:
                when = relative_time(parse_iso(str(event.get("time") or "")), now)
            except (TypeError, ValueError):
                when = ""
            name = str(event.get("account_name") or "ForgeSync")
            message = f"{name}  {event.get('message') or ''}".strip()
            item = QListWidgetItem()
            row = ActivityRow(level, when, message)
            item.setSizeHint(row.sizeHint())
            self.activity_list.addItem(item)
            self.activity_list.setItemWidget(item, row)
        self.refresh_conflicts()

    def refresh_conflicts(self) -> None:
        account = self._selected_account()
        relevant = [
            item
            for item in self.store.conflicts
            if not item.acknowledged and (account is None or item.account_id == account.id)
        ]
        if not relevant:
            self.conflict_line.setText("No conflicts waiting for review.")
            return
        preview = "; ".join(item.subject for item in relevant[:4])
        self.conflict_line.setText(
            f"{len(relevant)} conflict(s). Both copies were kept; names end with "
            f"forgesync-local or forgesync-cloud. {preview}"
        )

    def _dismiss_conflicts(self) -> None:
        account = self._selected_account()
        for item in list(self.store.conflicts):
            if item.acknowledged:
                continue
            if account is None or item.account_id == account.id:
                item.acknowledged = True
        self.store.save()
        self.refresh_conflicts()
        self.refresh_status()

    def _account_conflict_count(self, account) -> int:
        disk = 0
        try:
            disk = len(discover_conflicts(Path(account.local_path)))
        except OSError:
            disk = 0
        logged = sum(1 for item in self.store.conflicts if item.account_id == account.id and not item.acknowledged)
        return max(disk, logged)

    def _conflict_total(self) -> int:
        return sum(self._account_conflict_count(account) for account in self.store.accounts)

    def _conflict_resolved(self, account_id: str, original: str) -> None:
        self.store.conflicts = [
            item
            for item in self.store.conflicts
            if not (item.account_id == account_id and original in (item.subject, item.message))
        ]
        self.store.save()
        self.controller.request(account_id, reason="manual")
        self.reload_accounts(account_id)
        self.refresh_activity()

    def _conflict_failed(self, message: str) -> None:
        QMessageBox.warning(self, "Conflicts", message)

    def refresh_status(self) -> None:
        snap = self.controller.status_snapshot()
        text = describe_status(
            rclone_ok=bool(self.rclone_bin),
            paused=bool(snap["paused"]),
            running_name=snap["running_name"],
            conflict_count=self._conflict_total(),
        )
        self.pause_button.setText("Resume syncing" if snap["paused"] else "Pause syncing")
        account = self._selected_account()
        try:
            from datetime import datetime, timezone

            phrase = next_sync_phrase(
                account,
                now=datetime.now(timezone.utc),
                interval_minutes=self.store.settings.sync_interval_minutes,
                paused=bool(snap["paused"]),
                running_name=snap["running_name"],
                poll_seconds=self.store.settings.remote_poll_seconds if self.store.settings.instant_sync else None,
            )
        except (ValueError, TypeError):
            phrase = text
        self.statusBar().showMessage(f"{text} · {phrase}")
        self.refresh_tray()

    def refresh_tray(self) -> None:
        if self.tray is None:
            return
        snap = self.controller.status_snapshot()
        status = describe_status(
            rclone_ok=bool(self.rclone_bin),
            paused=bool(snap["paused"]),
            running_name=snap["running_name"],
            conflict_count=self._conflict_total(),
        )
        recent = [format_activity(event) for event in read_activity(self.store.directory, limit=6)]
        accounts = [(account.id, account.name) for account in self.store.accounts]
        self.tray.setIcon(icon_with_count(app_icon(), self._conflict_total()))
        self.tray.rebuild(
            status=status,
            paused=bool(snap["paused"]),
            recent=recent,
            accounts=accounts,
            callbacks={
                "pause": self.toggle_pause,
                "show": self._present,
                "quit": self.quit_app,
                "open": self.open_account_folder,
            },
        )

    def _on_controller_event(self, event: str, _payload: dict) -> None:
        if event in {"started", "finished", "paused", "resumed", "error"}:
            self.reload_accounts()
            self.refresh_activity()
        self.refresh_status()

    def _tray_activated(self, reason) -> None:
        if reason in {
            QSystemTrayIcon_Trigger(),
            QSystemTrayIcon_DoubleClick(),
        }:
            self._present()

    def _present(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def set_theme_preference(self, preference: str) -> None:
        self.store.settings.theme = preference
        self.store.save()
        self.apply_theme()

    def apply_theme(self) -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return
        self._resolved_theme = apply_application_theme(app, self.store.settings.theme)
        self.theme_button.setText("☾" if self._resolved_theme == "dark" else "☀")
        if session_bus_available() and not getattr(self, "_scheme_connected", False):
            try:
                hints = app.styleHints()
                signal = getattr(hints, "colorSchemeChanged", None)
                if signal is not None:
                    signal.connect(self._system_scheme_changed)
                    self._scheme_connected = True
            except Exception:
                pass
        self._mark_account_selection()

    def _system_scheme_changed(self, *_args) -> None:
        if self.store.settings.theme == "system":
            self.apply_theme()

    def _mark_account_selection(self) -> None:
        current = self.account_list.currentItem()
        for index in range(self.account_list.count()):
            item = self.account_list.item(index)
            card = self.account_list.itemWidget(item)
            if isinstance(card, AccountCard):
                card.set_selected(item is current)

    def _queue_watch_event(self, account_id: str, path: str) -> None:
        self._pending_watch.append((account_id, path))

    def _drain_local_changes(self) -> None:
        pending = self._pending_watch
        self._pending_watch = []
        if not self.store.settings.instant_sync:
            return
        now = time.monotonic()
        for account_id, _path in pending:
            if self.controller.busy_for(account_id):
                self.controller.request(account_id, reason="local")
            else:
                self._debouncer.push(account_id, now)
        for account_id in self._debouncer.ready(now):
            self.controller.request(account_id, reason="local")

    def _sync_folder_watch(self) -> None:
        if not self.store.settings.instant_sync:
            self._folder_watch.replace({})
            return
        folders = {
            account.id: account.local_path
            for account in self.store.accounts
            if account.enabled and not account.paused and account.armed and account.local_path
        }
        self._folder_watch.replace(folders)

    def quit_app(self) -> None:
        self._quitting = True
        self.stop_authorize_children()
        self._folder_watch.stop()
        if self.runner.running():
            self.runner.stop()
        if self.tray is not None:
            self.tray.hide()
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.quit()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.tray_available and not self._quitting:
            self.hide()
            event.ignore()
            return
        self.stop_authorize_children()
        self._folder_watch.stop()
        event.accept()


class _WatchHub(QObject):
    changed = Signal(str, str)


def QSystemTrayIcon_Trigger():
    from PySide6.QtWidgets import QSystemTrayIcon

    return QSystemTrayIcon.ActivationReason.Trigger


def QSystemTrayIcon_DoubleClick():
    from PySide6.QtWidgets import QSystemTrayIcon

    return QSystemTrayIcon.ActivationReason.DoubleClick

