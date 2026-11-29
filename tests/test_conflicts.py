from pathlib import Path

import pytest

from forgesync.desktop_open import open_argv
from forgesync.rclone_cmd import find_rclone
from forgesync.resolve import (
    ConflictCopy,
    ConflictPair,
    ResolveError,
    apply_resolution,
    discover_conflicts,
    kept_cloud_name,
    plan_resolution,
    preview_text,
    split_conflict_name,
)


def _write(root: Path, relative: str, text: str = "hello") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_names_and_path_edges():
    assert split_conflict_name("notes.txt.forgesync-local") == ("notes.txt", "local")
    assert split_conflict_name("archive.tar.gz.forgesync-cloud") == ("archive.tar.gz", "cloud")
    assert split_conflict_name("my notes.txt.forgesync-local") == ("my notes.txt", "local")
    assert split_conflict_name("Café.txt.forgesync-cloud") == ("Café.txt", "cloud")
    assert split_conflict_name("file.forgesync-local.txt") is None
    assert split_conflict_name(".forgesync-local") is None
    assert split_conflict_name("..forgesync-local") is None
    assert split_conflict_name("../secret.txt.forgesync-local") is None
    assert kept_cloud_name("Work/notes.txt") == "Work/notes.txt.kept-cloud"
    with pytest.raises(ResolveError):
        kept_cloud_name("../notes.txt")


def test_discover_pairs_nested_copies_and_skips_symlinks(tmp_path: Path):
    _write(tmp_path, "Work/Active/notes.txt.forgesync-local", "mine")
    _write(tmp_path, "Work/Active/notes.txt.forgesync-cloud", "theirs")
    _write(tmp_path, "Work/Active/file.forgesync-local.txt", "not a conflict")
    outside = tmp_path / "outside.txt"
    outside.write_text("nope", encoding="utf-8")
    link = tmp_path / "linked.txt.forgesync-local"
    link.symlink_to(outside)
    pairs = discover_conflicts(tmp_path)
    assert [pair.original for pair in pairs] == ["Work/Active/notes.txt"]
    assert pairs[0].local is not None and pairs[0].local.size == len("mine")
    assert pairs[0].cloud is not None and pairs[0].cloud.size == len("theirs")
    assert preview_text(tmp_path / pairs[0].local.relative_path) == "mine"
    binary = tmp_path / "bin.forgesync-local"
    binary.write_bytes(b"a\0b")
    assert preview_text(binary) == ""


def test_keep_local_cloud_and_both(tmp_path: Path):
    _write(tmp_path, "notes.txt.forgesync-local", "mine")
    _write(tmp_path, "notes.txt.forgesync-cloud", "theirs")
    pair = discover_conflicts(tmp_path)[0]
    apply_resolution(tmp_path, pair, "keep-local")
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert not (tmp_path / "notes.txt.forgesync-cloud").exists()
    assert discover_conflicts(tmp_path) == []

    _write(tmp_path, "other.txt.forgesync-local", "mine")
    _write(tmp_path, "other.txt.forgesync-cloud", "theirs")
    apply_resolution(tmp_path, discover_conflicts(tmp_path)[0], "keep-cloud")
    assert (tmp_path / "other.txt").read_text(encoding="utf-8") == "theirs"

    _write(tmp_path, "both.txt.forgesync-local", "mine")
    _write(tmp_path, "both.txt.forgesync-cloud", "theirs")
    apply_resolution(tmp_path, discover_conflicts(tmp_path)[0], "keep-both")
    assert (tmp_path / "both.txt").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "both.txt.kept-cloud").read_text(encoding="utf-8") == "theirs"


def test_existing_original_and_missing_side_are_refused(tmp_path: Path):
    _write(tmp_path, "notes.txt", "already")
    _write(tmp_path, "notes.txt.forgesync-local", "mine")
    _write(tmp_path, "notes.txt.forgesync-cloud", "theirs")
    pair = discover_conflicts(tmp_path)[0]
    with pytest.raises(ResolveError, match="already exists"):
        apply_resolution(tmp_path, pair, "keep-local")
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "already"
    assert (tmp_path / "notes.txt.forgesync-cloud").exists()

    only_cloud = ConflictPair(
        original="solo.txt",
        local=None,
        cloud=ConflictCopy("solo.txt.forgesync-cloud", "cloud", 1, 0),
    )
    with pytest.raises(ResolveError, match="local copy"):
        plan_resolution(only_cloud, "keep-local")
    with pytest.raises(ResolveError, match="both"):
        plan_resolution(only_cloud, "keep-both")
    escaped = ConflictPair(
        original="../secret.txt",
        local=ConflictCopy("notes.txt.forgesync-local", "local", 1, 0),
        cloud=None,
    )
    with pytest.raises(ResolveError, match="escapes"):
        plan_resolution(escaped, "keep-local")
    absolute = ConflictPair(
        original="/etc/passwd",
        local=ConflictCopy("notes.txt.forgesync-local", "local", 1, 0),
        cloud=None,
    )
    with pytest.raises(ResolveError, match="escapes"):
        plan_resolution(absolute, "keep-local")


def test_open_and_bundled_rclone(tmp_path: Path, monkeypatch):
    assert open_argv("https://example.test/auth", flatpak=True) == ["xdg-open", "https://example.test/auth"]
    assert open_argv("/tmp/notes.txt", flatpak=False) is None
    bundled = tmp_path / "rclone"
    bundled.write_text("#!/bin/sh\n", encoding="utf-8")
    bundled.chmod(0o755)
    monkeypatch.setattr("forgesync.rclone_cmd.BUNDLED_CANDIDATES", (str(bundled),))
    assert find_rclone("") == str(bundled)
    assert find_rclone(str(tmp_path / "missing")) is None
