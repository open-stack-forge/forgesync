from __future__ import annotations

import hashlib

from forgesync.models import normalize_remote_subpath


def filter_lines(paths: list[str]) -> list[str]:
    """Build rclone include rules for the selected remote folders.

    An empty list means the whole remote is in scope and no filters file is used.
    Parent directories are included only as directories so sibling folders stay out.
    """

    if not paths:
        return []
    lines: list[str] = []
    seen: set[str] = set()

    def add(line: str) -> None:
        if line not in seen:
            seen.add(line)
            lines.append(line)

    for raw in paths:
        path = normalize_remote_subpath(raw)
        if not path:
            continue
        parts = path.split("/")
        for index in range(len(parts)):
            joined = "/".join(parts[: index + 1])
            if index < len(parts) - 1:
                add(f"+ /{joined}/")
            else:
                add(f"+ /{joined}/")
                add(f"+ /{joined}/**")
    add("- *")
    return lines


def filters_digest(lines: list[str]) -> str:
    payload = "\n".join(lines).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
