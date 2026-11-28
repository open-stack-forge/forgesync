from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from forgesync.graph import (
    ADMIN_CONSENT_NOTE,
    DriveInfo,
    GraphClient,
    LibrarySelection,
    SiteInfo,
    collect_drive_root,
    collect_libraries,
    collect_my_drives,
    collect_site_by_input,
    collect_sites,
    identity_label_from_profile,
)
from forgesync.graph import ME_PATH
from forgesync.graph_http import UrllibGraph
from forgesync.gui.jobs import CapturedRun
from forgesync.models import ConfigError, MicrosoftIdentity, new_id, normalize_name
from forgesync.oauth import TokenError, access_token_from_blob, extract_auth_url, parse_token_blob, token_from_config_dump
from forgesync.present import suggested_local_folder
from forgesync.provision import assemble_google_account, assemble_microsoft_accounts, google_provision_command, onedrive_provision_commands
from forgesync.rclone_cmd import build_authorize_command, build_config_delete, build_config_dump


class _CallThread(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.succeeded.emit(self._fn())
        except Exception as exc:
            self.failed.emit(str(exc))


class AddAccountDialog(QDialog):
    """Pick a provider, sign in, and choose OneDrive or SharePoint libraries."""

    accounts_added = Signal(list)

    def __init__(self, store, rclone_bin: str | None, parent=None, graph_factory=None) -> None:
        super().__init__(parent)
        self.store = store
        self.rclone_bin = rclone_bin
        self._graph_factory = graph_factory or (lambda token: UrllibGraph(token))
        self.setWindowTitle("Add an account")
        self.resize(640, 520)

        self._token = ""
        self._access = ""
        self._graph: GraphClient | None = None
        self._identity_id = ""
        self._identity_is_new = True
        self._client_id = ""
        self._client_secret = ""
        self._profile_label = ""
        self._site: SiteInfo | None = None
        self._rows: list[dict] = []
        self._jobs: list[CapturedRun] = []
        self._thread: _CallThread | None = None
        self._created_remotes: list[str] = []
        self._tenant_for_review = ""
        self._pending_accounts = []
        self._auth_url = ""

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_provider_page())
        self.stack.addWidget(self._build_google_page())
        self.stack.addWidget(self._build_microsoft_page())
        self.stack.addWidget(self._build_target_page())
        self.stack.addWidget(self._build_sharepoint_page())
        self.stack.addWidget(self._build_review_page())

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.status)
        if not rclone_bin:
            self.status.setText("Install rclone before adding an account. The main window lists a command for this system.")

    def _build_provider_page(self) -> QWidget:
        page = QWidget()
        title = QLabel("Choose where the files live")
        title.setObjectName("accountTitle")
        intro = QLabel("ForgeSync keeps a local folder in step with the cloud, in both directions.")
        intro.setWordWrap(True)
        self.google_button = QPushButton("Google Drive")
        self.google_button.setObjectName("googleProvider")
        self.microsoft_button = QPushButton("Microsoft OneDrive and SharePoint")
        self.microsoft_button.setObjectName("microsoftProvider")
        google_help = QLabel("A Google account and one local folder.")
        ms_help = QLabel("Personal OneDrive, work or school OneDrive, or one or more SharePoint libraries.")
        ms_help.setWordWrap(True)
        self.google_button.clicked.connect(lambda: self.stack.setCurrentIndex(1))
        self.microsoft_button.clicked.connect(lambda: self.stack.setCurrentIndex(2))
        layout = QVBoxLayout(page)
        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addWidget(self.google_button)
        layout.addWidget(google_help)
        layout.addSpacing(8)
        layout.addWidget(self.microsoft_button)
        layout.addWidget(ms_help)
        layout.addStretch(1)
        return page

    def _build_google_page(self) -> QWidget:
        page = QWidget()
        self.google_name = QLineEdit("Google Drive")
        self.google_folder = QLineEdit(suggested_local_folder("Google Drive"))
        browse = QPushButton("Browse")
        browse.clicked.connect(lambda: self._browse_into(self.google_folder))
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.google_folder, 1)
        folder_row.addWidget(browse)
        self.google_client = QLineEdit(self.store.settings.google_client_id)
        self.google_secret = QLineEdit(self.store.settings.google_client_secret)
        self.google_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.google_paste = QLineEdit()
        self.google_paste.setPlaceholderText("Paste the token here if the browser step needs it")
        self.google_run = QCheckBox("Run the first sync after adding")
        self.google_run.setChecked(True)
        sign_in = QPushButton("Sign in with Google")
        sign_in.setObjectName("primary")
        sign_in.clicked.connect(self._google_sign_in)
        use_paste = QPushButton("Use pasted token")
        use_paste.clicked.connect(self._google_from_paste)
        open_url = QPushButton("Open sign-in page")
        open_url.clicked.connect(self._open_auth_url)
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Google Drive"))
        layout.addWidget(QLabel("Display name"))
        layout.addWidget(self.google_name)
        layout.addWidget(QLabel("Local folder"))
        layout.addLayout(folder_row)
        layout.addWidget(QLabel("Optional client ID and secret, if the shared sign-in client is refused"))
        layout.addWidget(self.google_client)
        layout.addWidget(self.google_secret)
        layout.addWidget(sign_in)
        layout.addWidget(open_url)
        layout.addWidget(self.google_paste)
        layout.addWidget(use_paste)
        layout.addWidget(self.google_run)
        layout.addStretch(1)
        layout.addWidget(back)
        return page

    def _build_microsoft_page(self) -> QWidget:
        page = QWidget()
        self.identity_combo = QComboBox()
        self.identity_combo.addItem("Sign in to a Microsoft account", "")
        for identity in self.store.identities:
            self.identity_combo.addItem(identity.label, identity.id)
        self.ms_label = QLineEdit("Microsoft account")
        self.ms_client = QLineEdit(self.store.settings.microsoft_client_id)
        self.ms_secret = QLineEdit(self.store.settings.microsoft_client_secret)
        self.ms_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.ms_paste = QLineEdit()
        self.ms_paste.setPlaceholderText("Paste the token here if the browser step needs it")
        sign_in = QPushButton("Sign in with Microsoft")
        sign_in.setObjectName("primary")
        sign_in.clicked.connect(self._microsoft_sign_in)
        use_existing = QPushButton("Continue with the selected sign-in")
        use_existing.clicked.connect(self._use_existing_identity)
        use_paste = QPushButton("Use pasted token")
        use_paste.clicked.connect(self._microsoft_from_paste)
        open_url = QPushButton("Open sign-in page")
        open_url.clicked.connect(self._open_auth_url)
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        note = QLabel(ADMIN_CONSENT_NOTE)
        note.setWordWrap(True)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Microsoft sign-in"))
        layout.addWidget(self.identity_combo)
        layout.addWidget(use_existing)
        layout.addWidget(QLabel("Label for a new sign-in"))
        layout.addWidget(self.ms_label)
        layout.addWidget(QLabel("Optional client ID and secret from your own tenant registration"))
        layout.addWidget(self.ms_client)
        layout.addWidget(self.ms_secret)
        layout.addWidget(sign_in)
        layout.addWidget(open_url)
        layout.addWidget(self.ms_paste)
        layout.addWidget(use_paste)
        layout.addWidget(note)
        layout.addWidget(back)
        return page

    def _build_target_page(self) -> QWidget:
        page = QWidget()
        mine = QPushButton("My OneDrive")
        mine.setObjectName("chooseOneDrive")
        mine.clicked.connect(self._load_my_drives)
        share = QPushButton("A SharePoint site")
        share.setObjectName("chooseSharePoint")
        share.clicked.connect(lambda: self.stack.setCurrentIndex(4))
        self.manual_id = QLineEdit()
        self.manual_id.setPlaceholderText("Drive ID")
        self.manual_type = QComboBox()
        self.manual_type.addItems(["personal", "business", "documentLibrary"])
        self.manual_tenant = QLineEdit()
        self.manual_tenant.setPlaceholderText("Optional tenant URL, https://contoso.sharepoint.com")
        self.manual_site = QLineEdit()
        self.manual_site.setPlaceholderText("Optional site name")
        lookup = QPushButton("Look up this drive ID")
        lookup.clicked.connect(self._lookup_drive_id)
        manual = QPushButton("Use this drive ID as entered")
        manual.clicked.connect(self._manual_drive)
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(2))
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("What should this sign-in sync?"))
        layout.addWidget(mine)
        layout.addWidget(QLabel("Personal or work drives returned for the signed-in user."))
        layout.addWidget(share)
        layout.addWidget(QLabel("Search for a site by name, or paste its URL, then pick libraries."))
        layout.addSpacing(12)
        layout.addWidget(QLabel("Or enter a drive ID directly"))
        layout.addWidget(self.manual_id)
        layout.addWidget(self.manual_type)
        layout.addWidget(self.manual_tenant)
        layout.addWidget(self.manual_site)
        layout.addWidget(lookup)
        layout.addWidget(manual)
        layout.addStretch(1)
        layout.addWidget(back)
        return page

    def _build_sharepoint_page(self) -> QWidget:
        page = QWidget()
        self.site_search = QLineEdit()
        self.site_search.setPlaceholderText("Site name")
        search = QPushButton("Search")
        search.clicked.connect(self._search_sites)
        search_row = QHBoxLayout()
        search_row.addWidget(self.site_search, 1)
        search_row.addWidget(search)
        self.site_url = QLineEdit()
        self.site_url.setPlaceholderText("https://contoso.sharepoint.com/sites/example")
        lookup = QPushButton("Look up URL")
        lookup.clicked.connect(self._lookup_url)
        url_row = QHBoxLayout()
        url_row.addWidget(self.site_url, 1)
        url_row.addWidget(lookup)
        self.site_list = QListWidget()
        libraries = QPushButton("List libraries for the selected site")
        libraries.setObjectName("primary")
        libraries.clicked.connect(self._load_libraries)
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(3))
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Find a SharePoint site"))
        layout.addLayout(search_row)
        layout.addLayout(url_row)
        layout.addWidget(self.site_list, 1)
        layout.addWidget(libraries)
        layout.addWidget(back)
        return page

    def _build_review_page(self) -> QWidget:
        page = QWidget()
        self.review_host = QVBoxLayout()
        self.review_run = QCheckBox("Run the first sync after adding")
        self.review_run.setChecked(True)
        add = QPushButton("Add selected")
        add.setObjectName("primary")
        add.clicked.connect(self._commit_microsoft)
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(3))
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Each checked item becomes its own sync entry and local folder."))
        layout.addLayout(self.review_host, 1)
        layout.addWidget(self.review_run)
        layout.addWidget(add)
        layout.addWidget(back)
        return page

    def _browse_into(self, line: QLineEdit) -> None:
        chosen = QFileDialog_get_dir(self, line.text())
        if chosen:
            line.setText(chosen)

    def _set_status(self, text: str) -> None:
        self.status.setText(text)

    def _open_auth_url(self) -> None:
        if self._auth_url:
            QDesktopServices.openUrl(QUrl(self._auth_url))
        else:
            self._set_status("The sign-in link appears here after rclone starts.")

    def _google_sign_in(self) -> None:
        self._start_authorize("drive", self.google_client.text().strip(), self.google_secret.text().strip(), self._google_token_ready)

    def _microsoft_sign_in(self) -> None:
        self._identity_is_new = True
        self._identity_id = new_id()
        self._start_authorize(
            "onedrive",
            self.ms_client.text().strip(),
            self.ms_secret.text().strip(),
            self._microsoft_token_ready,
        )

    def _start_authorize(self, provider: str, client_id: str, client_secret: str, callback) -> None:
        if not self.rclone_bin:
            self._set_status("rclone is not installed.")
            return
        self._client_id = client_id
        self._client_secret = client_secret
        argv = build_authorize_command(
            self.rclone_bin,
            provider,
            client_id=client_id,
            client_secret=client_secret,
        )
        job = CapturedRun(argv, self)
        self._jobs.append(job)
        job.done.connect(lambda code, out, err, cb=callback: self._authorize_finished(code, out, err, cb))
        self._set_status("Waiting for the browser sign-in. Use Open sign-in page if it does not appear.")
        job.start()

    def _authorize_finished(self, code: int, out: str, err: str, callback) -> None:
        combined = f"{out}\n{err}"
        url = extract_auth_url(combined)
        if url:
            self._auth_url = url
            QDesktopServices.openUrl(QUrl(url))
        if code != 0 and "{" not in combined:
            self._set_status(err.strip() or out.strip() or "Sign-in did not finish.")
            return
        try:
            token = parse_token_blob(combined)
        except TokenError as exc:
            self._set_status(str(exc))
            return
        callback(token)

    def _google_from_paste(self) -> None:
        try:
            token = parse_token_blob(self.google_paste.text())
        except TokenError as exc:
            self._set_status(str(exc))
            return
        self._client_id = self.google_client.text().strip()
        self._client_secret = self.google_secret.text().strip()
        self._google_token_ready(token)

    def _microsoft_from_paste(self) -> None:
        try:
            token = parse_token_blob(self.ms_paste.text())
        except TokenError as exc:
            self._set_status(str(exc))
            return
        self._identity_is_new = True
        self._identity_id = new_id()
        self._client_id = self.ms_client.text().strip()
        self._client_secret = self.ms_secret.text().strip()
        self._microsoft_token_ready(token)

    def _google_token_ready(self, token: str) -> None:
        self._token = token
        try:
            account = assemble_google_account(
                name=self.google_name.text(),
                local_path=self.google_folder.text(),
                armed=self.google_run.isChecked(),
            )
        except ConfigError as exc:
            self._set_status(str(exc))
            return
        command = google_provision_command(
            self.rclone_bin or "rclone",
            account,
            token,
            client_id=self._client_id,
            client_secret=self._client_secret,
        )
        self._run_creates([command], [account], identity=None)

    def _microsoft_token_ready(self, token: str) -> None:
        self._token = token
        try:
            self._access = access_token_from_blob(token)
        except TokenError as exc:
            self._set_status(str(exc))
            return
        self._graph = self._graph_factory(self._access)
        self._remember_profile()
        self.stack.setCurrentIndex(3)
        self._set_status("Choose OneDrive or a SharePoint site.")

    def _remember_profile(self) -> None:
        if self._graph is None:
            return

        def read_profile():
            return identity_label_from_profile(self._graph.get_json(ME_PATH))

        thread = _CallThread(read_profile, self)
        self._thread = thread
        thread.succeeded.connect(self._profile_ready)
        thread.failed.connect(lambda _message: None)
        thread.start()

    def _profile_ready(self, label: str) -> None:
        if label and self._identity_is_new:
            self._profile_label = label
            if self.ms_label.text().strip() in {"", "Microsoft account"}:
                self.ms_label.setText(label)

    def _use_existing_identity(self) -> None:
        identity_id = self.identity_combo.currentData()
        if not identity_id:
            self._set_status("Choose a saved sign-in, or sign in instead.")
            return
        identity = self.store.identity(identity_id)
        if identity is None or not self.rclone_bin:
            self._set_status("That sign-in is not available.")
            return
        accounts = self.store.accounts_for_identity(identity_id)
        remote = identity.anchor_remote
        if accounts and all(item.remote != remote for item in accounts):
            remote = accounts[0].remote
        self._identity_id = identity.id
        self._identity_is_new = False
        self._client_id = identity.client_id
        self._client_secret = identity.client_secret
        job = CapturedRun(build_config_dump(self.rclone_bin), self)
        self._jobs.append(job)
        job.done.connect(lambda code, out, err, name=remote: self._dump_ready(code, out, err, name))
        self._set_status("Reading the saved Microsoft token from rclone.")
        job.start()

    def _dump_ready(self, code: int, out: str, err: str, remote: str) -> None:
        if code != 0:
            self._set_status(err.strip() or "Could not read rclone's saved token.")
            return
        try:
            data = json.loads(out)
            token = token_from_config_dump(data, remote)
            self._access = access_token_from_blob(token)
        except (json.JSONDecodeError, TokenError) as exc:
            self._set_status(str(exc))
            return
        self._token = token
        self._graph = self._graph_factory(self._access)
        self.stack.setCurrentIndex(3)

    def _load_my_drives(self) -> None:
        if self._graph is None:
            self._set_status("Sign in first.")
            return
        self._site = None
        self._tenant_for_review = ""
        self._run_graph(lambda: collect_my_drives(self._graph), self._show_drives)

    def _search_sites(self) -> None:
        if self._graph is None:
            self._set_status("Sign in first.")
            return
        term = self.site_search.text()
        self._run_graph(lambda: collect_sites(self._graph, term), self._show_sites)

    def _lookup_url(self) -> None:
        if self._graph is None:
            self._set_status("Sign in first.")
            return
        text = self.site_url.text()
        self._run_graph(lambda: [collect_site_by_input(self._graph, text)], self._show_sites)

    def _load_libraries(self) -> None:
        item = self.site_list.currentItem()
        if item is None or self._graph is None:
            self._set_status("Select a site first.")
            return
        site: SiteInfo = item.data(0x0100)
        self._site = site
        self._tenant_for_review = ""

        def load():
            return collect_libraries(self._graph, site.site_id)

        self._run_graph(load, self._show_drives)

    def _lookup_drive_id(self) -> None:
        if self._graph is None:
            self._set_status("Sign in first.")
            return
        self._site = None
        self._tenant_for_review = self.manual_tenant.text().strip()
        drive_id = self.manual_id.text().strip()
        self._run_graph(lambda: [collect_drive_root(self._graph, drive_id)], self._show_drives)

    def _manual_drive(self) -> None:
        try:
            info = DriveInfo(
                drive_id=self.manual_id.text().strip(),
                name=self.manual_site.text().strip() or "Library",
                drive_type=self.manual_type.currentText(),
                web_url="",
            )
            # Validate early so the review page does not accept an empty id.
            LibrarySelection(
                drive_id=info.drive_id,
                drive_type=info.drive_type,
                library_name=info.name,
                tenant_url=self.manual_tenant.text().strip(),
                site_name=self.manual_site.text().strip(),
            )
        except (ConfigError, Exception) as exc:
            self._set_status(str(exc))
            return
        self._site = SiteInfo("", self.manual_site.text().strip(), "") if self.manual_site.text().strip() else None
        self._tenant_for_review = self.manual_tenant.text().strip()
        self._show_drives([info])

    def _run_graph(self, fn, callback) -> None:
        thread = _CallThread(fn, self)
        self._thread = thread
        thread.succeeded.connect(callback)
        thread.failed.connect(self._set_status)
        thread.start()
        self._set_status("Contacting Microsoft Graph…")

    def _show_sites(self, sites: list[SiteInfo]) -> None:
        self.site_list.clear()
        for site in sites:
            item = QListWidgetItem(f"{site.name}  {site.web_url}".strip())
            item.setData(0x0100, site)
            self.site_list.addItem(item)
        self.stack.setCurrentIndex(4)
        self._set_status(f"{len(sites)} site(s). Select one and list its libraries.")

    def _show_drives(self, drives: list[DriveInfo]) -> None:
        while self.review_host.count():
            child = self.review_host.takeAt(0)
            if child.widget() is not None:
                child.widget().deleteLater()
        self._rows = []
        seen_names: dict[str, int] = {}
        for drive in drives:
            seen_names[drive.name] = seen_names.get(drive.name, 0) + 1
        for drive in drives:
            suffix = drive.drive_id if seen_names.get(drive.name, 0) > 1 else ""
            row = self._make_review_row(drive, suffix)
            self._rows.append(row)
            self.review_host.addWidget(row["widget"])
        self.stack.setCurrentIndex(5)
        self._set_status("Choose libraries and a local folder for each one.")

    def _make_review_row(self, drive: DriveInfo, suffix: str) -> dict:
        widget = QWidget()
        box = QCheckBox()
        box.setChecked(True)
        name = QLineEdit(drive.name)
        kind = QLabel(drive.drive_type or "drive")
        default_name = drive.name
        if self._site and self._site.name:
            default_name = f"{self._site.name} {drive.name}"
        folder = QLineEdit(suggested_local_folder(default_name, suffix))
        browse = QPushButton("Browse")
        browse.clicked.connect(lambda _checked=False, line=folder: self._browse_into(line))
        row = QHBoxLayout(widget)
        row.addWidget(box)
        row.addWidget(name, 2)
        row.addWidget(kind)
        row.addWidget(folder, 3)
        row.addWidget(browse)
        return {"widget": widget, "check": box, "name": name, "folder": folder, "drive": drive}

    def _commit_microsoft(self) -> None:
        picks: list[LibrarySelection] = []
        names: dict[str, str] = {}
        folders: dict[str, str] = {}
        tenant = self._tenant_for_review
        for row in self._rows:
            if not row["check"].isChecked():
                continue
            drive: DriveInfo = row["drive"]
            site = self._site
            picks.append(
                LibrarySelection(
                    drive_id=drive.drive_id,
                    drive_type=drive.drive_type or self.manual_type.currentText(),
                    library_name=drive.name,
                    site_id=site.site_id if site else "",
                    site_name=site.name if site else self.manual_site.text().strip(),
                    site_url=site.web_url if site else "",
                    tenant_url=tenant,
                )
            )
            names[drive.drive_id] = row["name"].text()
            folders[drive.drive_id] = row["folder"].text()
        try:
            accounts = assemble_microsoft_accounts(
                identity_id=self._identity_id,
                picks=picks,
                names=names,
                local_paths=folders,
                armed=self.review_run.isChecked(),
            )
        except ConfigError as exc:
            self._set_status(str(exc))
            return
        identity = None
        if self._identity_is_new:
            try:
                label = normalize_name(self._profile_label or self.ms_label.text())
                identity = MicrosoftIdentity(
                    id=self._identity_id,
                    label=label,
                    anchor_remote=accounts[0].remote,
                    client_id=self._client_id,
                    client_secret=self._client_secret,
                )
            except ConfigError as exc:
                self._set_status(str(exc))
                return
        commands = onedrive_provision_commands(
            self.rclone_bin or "rclone",
            accounts,
            self._token,
            client_id=self._client_id,
            client_secret=self._client_secret,
        )
        self._run_creates(commands, accounts, identity)

    def _run_creates(self, commands: list[list[str]], accounts, identity) -> None:
        if not self.rclone_bin:
            self._set_status("rclone is not installed.")
            return
        self._pending_accounts = accounts
        self._pending_identity = identity
        self._create_commands = list(commands)
        self._created_remotes = []
        self._create_next()

    def _create_next(self) -> None:
        if not self._create_commands:
            self._store_new_accounts()
            return
        command = self._create_commands.pop(0)
        remote = command[3]
        job = CapturedRun(command, self)
        self._jobs.append(job)
        job.done.connect(lambda code, out, err, name=remote: self._created(code, out, err, name))
        self._set_status(f"Saving rclone remote {remote}")
        job.start()

    def _created(self, code: int, out: str, err: str, remote: str) -> None:
        if code != 0:
            self._set_status(err.strip() or out.strip() or f"Could not save {remote}")
            self._rollback_remotes()
            return
        self._created_remotes.append(remote)
        self._create_next()

    def _rollback_remotes(self) -> None:
        if not self.rclone_bin:
            return
        for remote in self._created_remotes:
            job = CapturedRun(build_config_delete(self.rclone_bin, remote), self)
            self._jobs.append(job)
            job.start()
        self._created_remotes = []

    def _store_new_accounts(self) -> None:
        try:
            if self._pending_identity is not None:
                self.store.add_identity(self._pending_identity, save=False)
            for account in self._pending_accounts:
                self.store.add_account(account, save=False)
            self.store.save()
        except ConfigError as exc:
            self._set_status(str(exc))
            self._rollback_remotes()
            return
        ids = [account.id for account in self._pending_accounts]
        self.accounts_added.emit(ids)
        self.accept()


def QFileDialog_get_dir(parent, current: str) -> str:
    from PySide6.QtWidgets import QFileDialog

    start = current if current and Path(current).exists() else str(Path.home())
    return QFileDialog.getExistingDirectory(parent, "Choose a local folder", start)
