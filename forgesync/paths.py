from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    """Return the ForgeSync configuration directory.

    Honors ``XDG_CONFIG_HOME`` and otherwise uses ``~/.config/forgesync``.
    """

    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "forgesync"


def autostart_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "autostart"


def state_dir() -> Path:
    """Return the ForgeSync state directory.

    Honors ``XDG_STATE_HOME`` and otherwise uses ``~/.local/state/forgesync``.
    Inside Flatpak this is the sandbox home (`~/.var/app/ca.openstackforge.ForgeSync/`).
    """

    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "forgesync"
