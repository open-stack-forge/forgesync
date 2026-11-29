"""Open a URL or file, using the desktop portal inside Flatpak."""

from __future__ import annotations

import os
import subprocess


def open_argv(target: str, *, flatpak: bool | None = None) -> list[str] | None:
    """Return an xdg-open command inside Flatpak, or None when Qt should open it."""

    if flatpak is None:
        flatpak = bool(os.environ.get("FLATPAK_ID"))
    if flatpak:
        return ["xdg-open", target]
    return None


def open_target(target: str) -> None:
    command = open_argv(target)
    if command is not None:
        subprocess.Popen(command, start_new_session=True)
        return
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    if "://" in target:
        QDesktopServices.openUrl(QUrl(target))
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))
