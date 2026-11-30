#!/usr/bin/env python3
"""Headless Add-account diagnosis: capture why the Flatpak browser never launched.

The 0.3.3 Flatpak still drove ``rclone authorize``, which printed a
``http://127.0.0.1:53682/auth?...`` helper URL. xdg-desktop-portal OpenURI
rejects or silently drops localhost and plain-http URLs, while ``xdg-open``
still returns success. Native OAuth opens ``https://accounts.google.com`` /
``https://login.microsoftonline.com`` instead, which the portal will launch.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forgesync.applog import log_line, log_path
from forgesync.desktop_open import fallback_open_commands
from forgesync.native_oauth import GOOGLE_AUTH_URL, MICROSOFT_AUTH_URL


def click_add_account() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from forgesync.config import Store
    from forgesync.gui.main_window import MainWindow
    from forgesync.paths import config_dir

    log_line("diagnose: starting offscreen Add account click")
    app = QApplication.instance() or QApplication(["forgesync-diagnose"])
    store = Store(config_dir())
    store.load()
    window = MainWindow(store, enable_tray=False, probe_rclone=False)
    window.show()
    app.processEvents()
    window._open_add_account_clicked()
    app.processEvents()
    dialog = window._add_dialog
    if dialog is None:
        raise SystemExit("Add account dialog did not open; see " + str(log_path()))
    dialog.google_button.click()
    app.processEvents()
    log_line("diagnose: Add account dialog opened")
    print(f"dialog-open log={log_path()}")
    window._quitting = True
    dialog.close()
    window.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-gui", action="store_true")
    args = parser.parse_args(argv)
    print("root-cause: portal OpenURI does not launch rclone's localhost helper URL")
    print(f"native-google: {GOOGLE_AUTH_URL}")
    print(f"native-microsoft: {MICROSOFT_AUTH_URL}")
    print("fallbacks:", fallback_open_commands(GOOGLE_AUTH_URL + "?client_id=x"))
    if args.skip_gui:
        return 0
    click_add_account()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
