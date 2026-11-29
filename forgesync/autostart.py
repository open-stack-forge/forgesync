from __future__ import annotations

import shutil
import sys
from pathlib import Path

from forgesync.paths import autostart_dir


def current_exec() -> str:
    found = shutil.which("forgesync")
    if found:
        return found
    argv0 = Path(sys.argv[0])
    if argv0.name.startswith("forgesync") and argv0.is_file():
        return str(argv0.resolve())
    return "forgesync"


def render_autostart(exec_line: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "# Maintainer: Open Stack Forge <info@openstackforge.ca>\n"
        "Name=ForgeSync\n"
        "GenericName=Cloud folder sync\n"
        "Comment=Two-way folder sync for Google Drive, OneDrive, and SharePoint\n"
        f"Exec={exec_line}\n"
        "Icon=forgesync\n"
        "Terminal=false\n"
        "Categories=Network;FileTransfer;\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def autostart_file() -> Path:
    return autostart_dir() / "forgesync.desktop"


def apply_autostart(enabled: bool, exec_line: str | None = None) -> Path:
    path = autostart_file()
    if not enabled:
        if path.exists():
            path.unlink()
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    command = exec_line or f"{current_exec()} --minimized"
    path.write_text(render_autostart(command), encoding="utf-8")
    return path
