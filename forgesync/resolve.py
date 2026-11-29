"""Pair and resolve rclone conflict copies inside one local folder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

LOCAL_SUFFIX = ".forgesync-local"
CLOUD_SUFFIX = ".forgesync-cloud"
KEPT_CLOUD_SUFFIX = ".kept-cloud"
CHOICES = ("keep-local", "keep-cloud", "keep-both")


class ResolveError(Exception):
    """A conflict cannot be resolved safely."""


@dataclass(frozen=True)
class ConflictCopy:
    relative_path: str
    side: str
    size: int
    modified: float


@dataclass(frozen=True)
class ConflictPair:
    original: str
    local: ConflictCopy | None
    cloud: ConflictCopy | None

    @property
    def key(self) -> str:
        return self.original


@dataclass(frozen=True)
class FileOp:
    kind: str
    source: str
    destination: str | None = None


def split_conflict_name(filename: str) -> tuple[str, str] | None:
    """Return (original filename, side) when the name ends with a conflict suffix."""

    if "/" in filename or "\\" in filename or "\x00" in filename:
        return None
    for suffix, side in ((LOCAL_SUFFIX, "local"), (CLOUD_SUFFIX, "cloud")):
        if filename.endswith(suffix) and len(filename) > len(suffix):
            base = filename[: -len(suffix)]
            if base in {"", ".", ".."}:
                return None
            return base, side
    return None


def kept_cloud_name(original: str) -> str:
    if not _safe_relative(original):
        raise ResolveError("Path escapes the sync folder")
    parent, name = _split(original)
    renamed = f"{name}{KEPT_CLOUD_SUFFIX}"
    return f"{parent}/{renamed}" if parent else renamed


def discover_conflicts(root: Path) -> list[ConflictPair]:
    """Walk a sync folder and pair local and cloud conflict copies."""

    root = Path(root)
    if not root.is_dir():
        return []
    grouped: dict[str, dict[str, ConflictCopy]] = {}
    root_resolved = root.resolve()
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if name not in {".", ".."}]
        for filename in filenames:
            parsed = split_conflict_name(filename)
            if parsed is None:
                continue
            base, side = parsed
            full = Path(directory) / filename
            try:
                if full.is_symlink() or not full.is_file():
                    continue
                relative_dir = Path(directory).resolve().relative_to(root_resolved)
            except (OSError, ValueError):
                continue
            relative_dir_text = "" if str(relative_dir) == "." else relative_dir.as_posix()
            original = f"{relative_dir_text}/{base}" if relative_dir_text else base
            copy_path = f"{relative_dir_text}/{filename}" if relative_dir_text else filename
            if not _safe_relative(original) or not _safe_relative(copy_path):
                continue
            try:
                stat = full.lstat()
            except OSError:
                continue
            grouped.setdefault(original, {})[side] = ConflictCopy(
                relative_path=copy_path,
                side=side,
                size=stat.st_size,
                modified=stat.st_mtime,
            )
    pairs = [
        ConflictPair(original=original, local=sides.get("local"), cloud=sides.get("cloud"))
        for original, sides in grouped.items()
    ]
    return sorted(pairs, key=lambda pair: pair.original)


def plan_resolution(pair: ConflictPair, choice: str) -> list[FileOp]:
    if choice not in CHOICES:
        raise ResolveError("Unknown resolution")
    if not _safe_relative(pair.original):
        raise ResolveError("Path escapes the sync folder")
    if choice == "keep-local":
        if pair.local is None:
            raise ResolveError("The local copy is missing")
        ops = []
        if pair.cloud is not None:
            ops.append(FileOp("delete", pair.cloud.relative_path))
        ops.append(FileOp("rename", pair.local.relative_path, pair.original))
        return ops
    if choice == "keep-cloud":
        if pair.cloud is None:
            raise ResolveError("The cloud copy is missing")
        ops = []
        if pair.local is not None:
            ops.append(FileOp("delete", pair.local.relative_path))
        ops.append(FileOp("rename", pair.cloud.relative_path, pair.original))
        return ops
    if pair.local is None or pair.cloud is None:
        raise ResolveError("Keep both needs the local copy and the cloud copy")
    return [
        FileOp("rename", pair.local.relative_path, pair.original),
        FileOp("rename", pair.cloud.relative_path, kept_cloud_name(pair.original)),
    ]


def apply_resolution(root: Path, pair: ConflictPair, choice: str) -> list[FileOp]:
    """Apply a resolution inside ``root`` or raise without partial changes."""

    ops = plan_resolution(pair, choice)
    root_resolved = Path(root).resolve()
    prepared: list[tuple[str, Path, Path | None]] = []
    for op in ops:
        source = _contained(root_resolved, op.source)
        if source.is_symlink() or not source.is_file():
            raise ResolveError(f"Missing conflict copy {op.source}")
        destination = None
        if op.destination is not None:
            destination = _contained(root_resolved, op.destination)
            if destination.exists() and destination != source:
                raise ResolveError(f"{op.destination} already exists")
        prepared.append((op.kind, source, destination))
    for kind, source, destination in prepared:
        if kind == "delete":
            source.unlink()
        elif kind == "rename" and destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.rename(destination)
        else:
            raise ResolveError("Unknown file operation")
    return ops


def preview_text(path: Path, limit: int = 400) -> str:
    """Return a short text preview, or an empty string for binary files."""

    file_path = Path(path)
    try:
        if file_path.is_symlink() or not file_path.is_file():
            return ""
        data = file_path.read_bytes()[:limit]
    except OSError:
        return ""
    if b"\x00" in data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def format_modified(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def _safe_relative(path: str) -> bool:
    if not path or path.startswith(("/", "\\")) or "\x00" in path:
        return False
    parts = path.replace("\\", "/").split("/")
    return all(part not in {"", ".", ".."} for part in parts)


def _split(path: str) -> tuple[str, str]:
    slash = path.rfind("/")
    if slash < 0:
        return "", path
    return path[:slash], path[slash + 1 :]


def _contained(root: Path, relative: str) -> Path:
    if not _safe_relative(relative):
        raise ResolveError("Path escapes the sync folder")
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        raise ResolveError("Path escapes the sync folder")
    if candidate.is_symlink():
        raise ResolveError("Refusing to change a symlink")
    return candidate
