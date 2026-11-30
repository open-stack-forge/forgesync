"""Append-only application log for sign-in and other desktop events."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from forgesync.paths import state_dir


def log_path() -> Path:
    return state_dir() / "forgesync.log"


def log_line(message: str) -> None:
    """Write one line to ``~/.local/state/forgesync/forgesync.log`` (or XDG)."""

    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {message.rstrip()}\n")
    except OSError:
        return
