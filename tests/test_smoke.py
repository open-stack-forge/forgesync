from pathlib import Path

from PySide6.QtWidgets import QApplication, QPushButton

from forgesync.config import Store
from forgesync.gui.add_account import AddAccountDialog
from forgesync.gui.main_window import MainWindow
from forgesync.gui.tray import build_qmenu
from forgesync.models import MicrosoftIdentity, SyncAccount, make_remote_name
from forgesync.tray_menu import tray_menu_spec


def test_main_window_and_add_account_open_offscreen(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setattr("forgesync.gui.main_window.find_rclone", lambda _path="": None)
    store = Store(tmp_path / "config")
    store.load()
    window = MainWindow(store, enable_tray=False, probe_rclone=False)
    window.show()
    qapp.processEvents()
    assert window.windowTitle() == "ForgeSync"
    assert window.tabs.tabText(0) == "Folders"
    assert window.tabs.tabText(1) == "Settings"
    assert window.tabs.tabText(2) == "Conflicts"
    assert "Merge as text" in [child.text() for child in window.conflicts_panel.findChildren(QPushButton)]
    assert window.activity_title.text() == "Recent activity"
    window.probe_rclone()
    qapp.processEvents()
    assert window.banner.isVisible()
    assert "rclone" in window.banner.text()
    dialog = AddAccountDialog(store, None, window)
    dialog.show()
    qapp.processEvents()
    assert dialog.google_button.text() == "Google Drive"
    assert "SharePoint" in dialog.microsoft_button.text()
    dialog.close()
    identity = "a" * 32
    library = "c" * 32
    store.add_identity(
        MicrosoftIdentity(id=identity, label="ada@contoso.com", anchor_remote=make_remote_name("onedrive", library)),
        save=False,
    )
    store.add_account(
        SyncAccount(
            id=library,
            name="Falcon library",
            provider="onedrive",
            remote=make_remote_name("onedrive", library),
            local_path=str(tmp_path / "library"),
            drive_type="documentLibrary",
            drive_id="b!library",
            identity_id=identity,
            sync_entire_drive=False,
            selected_paths=["Specifications"],
            site_name="Project Falcon",
        )
    )
    window.reload_accounts(library)
    qapp.processEvents()
    window.browser.set_children("", ["Specifications", "Site photos"])
    qapp.processEvents()
    assert window.account_title.text() == "Falcon library"
    assert window.browser.tree.topLevelItemCount() == 2
    spec = tray_menu_spec("Idle", False, ["12:04  success  Notes  Sync finished"], [])
    menu = build_qmenu(spec, {"pause": lambda: None, "show": lambda: None, "quit": lambda: None, "open": lambda _aid: None})
    labels = [action.text() for action in menu.actions()]
    assert "Pause syncing" in labels
    assert "Open local folder" in labels
    assert "Quit" in labels
    window._quitting = True
    window.close()


def test_version_flag(capsys):
    from forgesync.app import main

    assert main(["--version"]) == 0
    assert "ForgeSync" in capsys.readouterr().out
