from __future__ import annotations

from forgesync.models import normalize_remote_subpath


def covers(parent: str, path: str) -> bool:
    return path == parent or path.startswith(parent + "/")


def normalize_selection(paths: list[str]) -> list[str]:
    """Keep the shortest folders that already include the others."""

    cleaned: list[str] = []
    ordered = sorted({normalize_remote_subpath(path) for path in paths if path.strip()}, key=len)
    for path in ordered:
        if not path:
            continue
        if any(covers(kept, path) for kept in cleaned):
            continue
        cleaned.append(path)
    return cleaned


def with_check(selected: list[str], path: str) -> list[str]:
    path = normalize_remote_subpath(path)
    if not path:
        return list(selected)
    if any(covers(item, path) for item in selected):
        return list(selected)
    return normalize_selection([*selected, path])


def with_uncheck(selected: list[str], path: str) -> list[str]:
    path = normalize_remote_subpath(path)
    return [item for item in selected if item != path]


def is_checked(selected: list[str], path: str, *, entire: bool) -> bool:
    if entire:
        return True
    path = normalize_remote_subpath(path)
    return any(covers(item, path) for item in selected)


def is_explicit(selected: list[str], path: str) -> bool:
    path = normalize_remote_subpath(path)
    return path in selected
