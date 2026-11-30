"""Open a URL or file, using the desktop portal inside Flatpak."""

from __future__ import annotations

import os
import subprocess

from forgesync.applog import log_line


def open_argv(target: str, *, flatpak: bool | None = None) -> list[str] | None:
    """Return an xdg-open command inside Flatpak, or None when Qt should open it."""

    if flatpak is None:
        flatpak = bool(os.environ.get("FLATPAK_ID"))
    if flatpak:
        return ["xdg-open", target]
    return None


def open_target(target: str) -> bool:
    """Open ``target`` in the host browser or file manager. Return True if a launcher started."""

    command = open_argv(target)
    if command is None:
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            opened = (
                QDesktopServices.openUrl(QUrl(target))
                if "://" in target
                else QDesktopServices.openUrl(QUrl.fromLocalFile(target))
            )
            if opened:
                log_line(f"open via Qt: {target}")
                return True
            log_line(f"Qt openUrl returned false for {target}")
        except Exception as exc:
            log_line(f"Qt openUrl failed for {target}: {exc}")
        command = ["xdg-open", target]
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
