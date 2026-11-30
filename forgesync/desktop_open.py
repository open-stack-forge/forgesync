"""Open a URL or file, using Qt first, then the desktop portal inside Flatpak."""

from __future__ import annotations

import os
import shutil
import subprocess

from forgesync.applog import log_line


def fallback_open_commands(target: str) -> list[list[str]]:
    """Portal-friendly launchers used after QDesktopServices.openUrl."""

    commands: list[list[str]] = []
    if shutil.which("gio"):
        commands.append(["gio", "open", target])
    if shutil.which("xdg-open"):
        commands.append(["xdg-open", target])
    elif not commands:
        commands.append(["xdg-open", target])
    return commands


def open_argv(target: str, *, flatpak: bool | None = None) -> list[str] | None:
    """Return a portal launcher for tests. Production always tries Qt first."""

    if flatpak is None:
        flatpak = bool(os.environ.get("FLATPAK_ID"))
    if not flatpak:
        return None
    commands = fallback_open_commands(target)
    return commands[0] if commands else ["xdg-open", target]


def open_target(target: str) -> bool:
    """Open ``target`` in the host browser or file manager. Return True if a launcher started.

    Order: QDesktopServices.openUrl, then ``gio open``, then ``xdg-open``. A True
    return still does not guarantee the portal accepted the URL; the UI always
    keeps a copyable link.
    """

    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        url = QUrl(target) if "://" in target else QUrl.fromLocalFile(target)
        opened = bool(QDesktopServices.openUrl(url))
        if opened:
            log_line(f"open via Qt: {target}")
            return True
        log_line(f"Qt openUrl returned false for {target}")
    except Exception as exc:
        log_line(f"Qt openUrl failed for {target}: {exc}")
    for command in fallback_open_commands(target):
        log_line(f"open via {' '.join(command)}")
        try:
            subprocess.Popen(
                command,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError as exc:
            log_line(f"open failed for {target}: {exc}")
    return False
