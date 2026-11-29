"""Pair and resolve rclone conflict copies inside one local folder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

LOCAL_SUFFIX = ".forgesync-local"
CLOUD_SUFFIX = ".forgesync-cloud"
KEPT_CLOUD_SUFFIX = ".kept-cloud"
CHOICES = ("keep-local", "keep-cloud", "keep-both", "merge-text")
MERGE_LIMIT = 8 * 1024 * 1024
HEX_ROW = 16
PREVIEW_HEX_BYTES = 256

_IMAGE_TYPES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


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
    other: str | None = None


@dataclass(frozen=True)
class FilePreview:
    kind: str
    text: str
    mime: str
    size: int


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


def unique_kept_cloud_name(original: str, occupied: set[str] | None = None) -> str:
    """Return a .kept-cloud name that is not already used."""

    occupied = occupied or set()
    candidate = kept_cloud_name(original)
    if candidate not in occupied:
        return candidate
    parent, name = _split(original)
    for index in range(1, 10001):
        renamed = f"{name}{KEPT_CLOUD_SUFFIX}-{index}"
        candidate = f"{parent}/{renamed}" if parent else renamed
        if candidate not in occupied:
            return candidate
    raise ResolveError("Could not find a free .kept-cloud name")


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


def plan_resolution(pair: ConflictPair, choice: str, *, kept_cloud: str | None = None) -> list[FileOp]:
    if choice not in CHOICES:
        raise ResolveError("Unknown resolution")
    if not _safe_relative(pair.original):
        raise ResolveError("Path escapes the sync folder")
    if choice == "keep-local":
        if pair.local is None:
            raise ResolveError("The local copy is missing")
        ops = [FileOp("replace", pair.local.relative_path, pair.original)]
        if pair.cloud is not None:
            ops.append(FileOp("delete", pair.cloud.relative_path))
        return ops
    if choice == "keep-cloud":
        if pair.cloud is None:
            raise ResolveError("The cloud copy is missing")
        ops = [FileOp("replace", pair.cloud.relative_path, pair.original)]
        if pair.local is not None:
            ops.append(FileOp("delete", pair.local.relative_path))
        return ops
    if pair.local is None or pair.cloud is None:
        if choice == "keep-both":
            raise ResolveError("Keep both needs the local copy and the cloud copy")
        raise ResolveError("Merge as text needs the local copy and the cloud copy")
    if choice == "merge-text":
        return [
            FileOp("merge", pair.local.relative_path, pair.original, other=pair.cloud.relative_path),
            FileOp("delete", pair.local.relative_path),
            FileOp("delete", pair.cloud.relative_path),
        ]
    destination = kept_cloud or kept_cloud_name(pair.original)
    if not _safe_relative(destination):
        raise ResolveError("Path escapes the sync folder")
    return [
        FileOp("replace", pair.local.relative_path, pair.original),
        FileOp("rename", pair.cloud.relative_path, destination),
    ]


def apply_resolution(root: Path, pair: ConflictPair, choice: str) -> list[FileOp]:
    """Apply a resolution inside ``root`` or raise without partial changes."""

    kept = None
    if choice == "keep-both":
        kept = unique_kept_cloud_name(pair.original, _occupied_names(root, pair))
    ops = plan_resolution(pair, choice, kept_cloud=kept)
    root_resolved = Path(root).resolve()
    prepared: list[tuple[FileOp, Path, Path | None, Path | None]] = []
    for op in ops:
        source = _contained(root_resolved, op.source)
        if source.is_symlink() or not source.is_file():
            raise ResolveError(f"Missing conflict copy {op.source}")
        destination = None
        other = None
        if op.destination is not None:
            destination = _contained(root_resolved, op.destination)
            if destination.exists() and destination != source:
                if destination.is_symlink() or destination.is_dir():
                    raise ResolveError(f"{op.destination} is not a regular file")
                if op.kind == "rename":
                    raise ResolveError(f"{op.destination} already exists")
        if op.other is not None:
            other = _contained(root_resolved, op.other)
            if other.is_symlink() or not other.is_file():
                raise ResolveError(f"Missing conflict copy {op.other}")
        if op.kind == "merge":
            _read_text_for_merge(source)
            if other is None:
                raise ResolveError("Merge as text needs the local copy and the cloud copy")
            _read_text_for_merge(other)
        prepared.append((op, source, destination, other))
    for op, source, destination, other in prepared:
        if op.kind == "delete":
            if source.exists():
                source.unlink()
        elif op.kind == "merge" and destination is not None and other is not None:
            text = merged_text(_read_text_for_merge(source), _read_text_for_merge(other))
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(text, encoding="utf-8")
        elif op.kind in {"rename", "replace"} and destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.replace(destination)
        else:
            raise ResolveError("Unknown file operation")
    return ops


def preview_file(path: Path, limit: int = 400) -> FilePreview:
    """Return a text, hex, or image preview for a conflict copy."""

    file_path = Path(path)
    try:
        if file_path.is_symlink() or not file_path.is_file():
            return FilePreview("empty", "", "application/octet-stream", 0)
        size = file_path.stat().st_size
        data = file_path.read_bytes()[: max(limit, PREVIEW_HEX_BYTES, 16)]
    except OSError:
        return FilePreview("empty", "", "application/octet-stream", 0)
    mime = sniff_mime(data)
    if mime.startswith("image/"):
        return FilePreview("image", f"{mime} · {format_size(size)}", mime, size)
    if _is_text(data):
        try:
            text = data[:limit].decode("utf-8")
        except UnicodeDecodeError:
            text = format_hex_dump(data, PREVIEW_HEX_BYTES, size)
            return FilePreview("hex", f"{mime} · {format_size(size)}\n{text}", mime, size)
        return FilePreview("text", text, "text/plain", size)
    dump = format_hex_dump(data, PREVIEW_HEX_BYTES, size)
    return FilePreview("hex", f"{mime} · {format_size(size)}\n{dump}", mime, size)


def preview_text(path: Path, limit: int = 400) -> str:
    """Return a short preview. Binary files get a hex dump instead of an empty string."""

    return preview_file(path, limit).text


def sniff_mime(data: bytes) -> str:
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    for magic, mime in _IMAGE_TYPES:
        if data.startswith(magic):
            return mime
    if not data:
        return "application/octet-stream"
    if _is_text(data):
        return "text/plain"
    return "application/octet-stream"


def format_hex_dump(data: bytes, limit: int = PREVIEW_HEX_BYTES, size: int | None = None) -> str:
    chunk = data[:limit]
    lines = []
    for offset in range(0, len(chunk), HEX_ROW):
        row = chunk[offset : offset + HEX_ROW]
        hexpart = " ".join(f"{byte:02x}" for byte in row)
        ascii_part = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in row)
        lines.append(f"{offset:08x}  {hexpart:<47}  {ascii_part}")
    total = size if size is not None else len(data)
    if total > len(chunk):
        lines.append(f"... {total - len(chunk)} more bytes")
    return "\n".join(lines)


def merged_text(local: str, cloud: str) -> str:
    local_body = local if local.endswith("\n") or local == "" else f"{local}\n"
    cloud_body = cloud if cloud.endswith("\n") or cloud == "" else f"{cloud}\n"
    return f"<<<<<<< Local\n{local_body}=======\n{cloud_body}>>>>>>> Cloud\n"


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def format_modified(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def _is_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _read_text_for_merge(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ResolveError(f"Could not read {path.name}") from exc
    if len(data) > MERGE_LIMIT:
        raise ResolveError("File is too large to merge as text")
    if not _is_text(data):
        raise ResolveError("Binary files cannot be merged as text")
    return data.decode("utf-8")


def _occupied_names(root: Path, pair: ConflictPair) -> set[str]:
    occupied: set[str] = set()
    root = Path(root)
    if not root.is_dir():
        return occupied
    root_resolved = root.resolve()
    skip = {copy.relative_path for copy in (pair.local, pair.cloud) if copy is not None}
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if name not in {".", ".."}]
        for filename in filenames:
            full = Path(directory) / filename
            try:
                relative = full.resolve().relative_to(root_resolved).as_posix()
            except (OSError, ValueError):
                continue
            if relative not in skip:
                occupied.add(relative)
    return occupied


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
