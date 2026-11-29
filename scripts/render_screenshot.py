"""Render an offscreen ForgeSync window with sample accounts."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from forgesync.activity import append_activity
from forgesync.config import Store
from forgesync.models import MicrosoftIdentity, SyncAccount, make_remote_name


def main() -> int:
    home = Path(os.environ.get("HOME", "/tmp"))
    config = Path(os.environ.get("FORGESYNC_SCREENSHOT_CONFIG", "/tmp/forgesync-screenshot"))
    if config.exists():
        for child in config.iterdir():
            if child.is_file():
                child.unlink()
    store = Store(config)
    identity = "a" * 32
    google_id = "b" * 32
    library_id = "c" * 32
    now = datetime.now(timezone.utc) - timedelta(minutes=4)
    recent = datetime.now(timezone.utc) - timedelta(seconds=12)
    store.add_identity(
        MicrosoftIdentity(
            id=identity,
            label="ada@contoso.com",
            anchor_remote=make_remote_name("onedrive", library_id),
        ),
        save=False,
    )
    store.add_account(
        SyncAccount(
            id=google_id,
            name="Field notes",
            provider="drive",
            remote=make_remote_name("drive", google_id),
            local_path=str(home / "ForgeSync" / "Field notes"),
            armed=True,
            bootstrapped=True,
            last_status="ok",
            last_sync_at=recent.isoformat(),
            last_message="Sync finished",
        ),
        save=False,
    )
    store.add_account(
        SyncAccount(
            id=library_id,
            name="Falcon library",
            provider="onedrive",
            remote=make_remote_name("onedrive", library_id),
            local_path=str(home / "ForgeSync" / "Falcon library"),
            drive_type="documentLibrary",
            drive_id="b!falconlibrary0001",
            identity_id=identity,
            site_name="Project Falcon",
            site_url="https://contoso.sharepoint.com/sites/falcon",
            library_name="Specifications",
            sync_entire_drive=False,
            selected_paths=["Specifications"],
            armed=True,
            bootstrapped=True,
            last_status="ok",
            last_sync_at=recent.isoformat(),
            last_message="Sync finished",
        )
    )
    append_activity(
        store.directory,
        {
            "time": (now - timedelta(minutes=20)).isoformat(),
            "level": "info",
            "account_id": google_id,
            "account_name": "Field notes",
            "message": "Sync started",
        },
    )
    append_activity(
        store.directory,
        {
            "time": now.isoformat(),
            "level": "success",
            "account_id": library_id,
            "account_name": "Falcon library",
            "message": "Sync finished",
        },
    )

    app = QApplication.instance() or QApplication(["forgesync-screenshot"])
    from forgesync.gui.main_window import MainWindow

    window = MainWindow(store, enable_tray=False, probe_rclone=False, assume_rclone=False)
    window.rclone_bin = None
    for index in range(window.account_list.count()):
        item = window.account_list.item(index)
        if item.data(256) == library_id:
            window.account_list.setCurrentItem(item)
            break
    window.browser.set_children("", ["Specifications", "Site photos", "Shared contracts"])
    window.browser.set_children("Specifications", ["Drafts", "Issued"])
    top = window.browser.tree.topLevelItem(0)
    if top is not None:
        top.setExpanded(True)
    window.refresh_activity()
    window.rclone_bin = "/usr/bin/rclone"
    window.controller.rclone_override = ""
    window.tabs.setCurrentIndex(0)
    window.refresh_status()

    def grab(preference: str, filename: str, fill: int) -> None:
        window.set_theme_preference(preference)
        window.resize(1120, 740)
        window.show()
        app.processEvents()
        image = QImage(window.size(), QImage.Format.Format_ARGB32)
        image.fill(fill)
        window.render(image)
        destination = ROOT / "docs" / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not image.save(str(destination)):
            raise SystemExit(f"Could not write {destination}")
        print(destination)

    grab("light", "screenshot-light.png", 0xFFF3F5F8)
    grab("dark", "screenshot-dark.png", 0xFF12141A)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
