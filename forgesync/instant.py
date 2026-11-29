"""Debounce and ignore rules for local instant sync."""

from __future__ import annotations

import os

_IGNORED_PARTS = {".rclone"}


def should_ignore_watch_path(path: str) -> bool:
    """True for rclone temporary and partial files that should not start a sync."""

    if not path:
        return True
    name = os.path.basename(path.rstrip("/"))
    if not name or name in {".", ".."}:
        return True
    lowered = name.lower()
    if lowered.endswith(".partial") or ".partial." in lowered or lowered.endswith(".partial~"):
        return True
    if lowered.startswith(".rclone") or "rclone-tmp" in lowered:
        return True
    parts = {part.lower() for part in path.replace("\\", "/").split("/")}
    if parts & _IGNORED_PARTS:
        return True
    return False


class Debouncer:
    """Hold a key until it has been quiet for ``delay`` seconds."""

    def __init__(self, delay: float = 3.0) -> None:
        self.delay = delay
        self._deadline: dict[str, float] = {}

    def push(self, key: str, now: float) -> None:
        self._deadline[key] = now + self.delay

    def ready(self, now: float) -> list[str]:
        due = [key for key, deadline in self._deadline.items() if deadline <= now]
        for key in due:
            del self._deadline[key]
        return due

    def pending(self) -> list[str]:
        return list(self._deadline)
