from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from forgesync import __version__
from forgesync.applog import log_line
from forgesync.autostart import apply_autostart
from forgesync.config import Store
from forgesync.paths import config_dir


def quiet_portal_logs() -> None:
    """Skip Qt's xdg-desktop-portal queries when there is no session bus."""

    if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    extra = "qt.qpa.xdgdesktopportal=false;qt.qpa.services=false"
    existing = os.environ.get("QT_LOGGING_RULES", "").strip()
    if extra in existing:
        return
    os.environ["QT_LOGGING_RULES"] = f"{existing};{extra}" if existing else extra


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="forgesync",
        description="Two-way folder sync for Google Drive, OneDrive, and SharePoint.",
    )
    parser.add_argument("--version", action="store_true", help="Print the ForgeSync version and exit")
    parser.add_argument("--minimized", action="store_true", help="Start with the window hidden when a tray is available")
    parser.add_argument("--config-dir", default="", help="Use this configuration directory instead of ~/.config/forgesync")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.version:
        print(f"ForgeSync {__version__}")
        return 0

    from PySide6.QtWidgets import QApplication

    from forgesync.gui.main_window import MainWindow

    quiet_portal_logs()
    if os.environ.get("FLATPAK_ID"):
        os.environ.setdefault("BROWSER", "xdg-open")
    log_line(f"ForgeSync {__version__} starting flatpak={bool(os.environ.get('FLATPAK_ID'))}")
    qt_argv = sys.argv if argv is None else ["forgesync", *argv]
    app = QApplication.instance() or QApplication(qt_argv)
    app.setApplicationName("ForgeSync")
    app.setOrganizationName("OpenStackForge")
    app.setStyle("Fusion")

    directory = config_dir() if not args.config_dir else Path(args.config_dir)
    store = Store(directory)
    store.load()
    if store.settings.launch_at_login:
        apply_autostart(True)

    window = MainWindow(store)
    app.aboutToQuit.connect(window.stop_authorize_children)
    minimized = args.minimized or store.settings.start_minimized
    if minimized and window.tray_available:
        window.hide()
    else:
        window.show()
    if not window.tray_available:
        app.setQuitOnLastWindowClosed(True)
    else:
        app.setQuitOnLastWindowClosed(False)
    return app.exec()
