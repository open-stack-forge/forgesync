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
    merged_text,
    plan_resolution,
    preview_file,
    preview_text,
    split_conflict_name,
    unique_kept_cloud_name,
)

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
    b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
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
    assert unique_kept_cloud_name("notes.txt") == "notes.txt.kept-cloud"
    assert unique_kept_cloud_name("notes.txt", {"notes.txt.kept-cloud"}) == "notes.txt.kept-cloud-1"
    assert unique_kept_cloud_name("notes.txt", {"notes.txt.kept-cloud", "notes.txt.kept-cloud-1"}) == "notes.txt.kept-cloud-2"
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
    preview = preview_file(binary)
    assert preview.kind == "hex"
    assert "61 00 62" in preview.text
    assert "application/octet-stream" in preview.text
    image = tmp_path / "dot.png.forgesync-local"
    image.write_bytes(PNG_1X1)
    image_preview = preview_file(image)
    assert image_preview.kind == "image"
    assert image_preview.mime == "image/png"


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


def test_existing_original_is_replaced_and_kept_cloud_is_unique(tmp_path: Path):
    _write(tmp_path, "notes.txt", "already")
    _write(tmp_path, "notes.txt.forgesync-local", "mine")
    _write(tmp_path, "notes.txt.forgesync-cloud", "theirs")
    pair = discover_conflicts(tmp_path)[0]
    apply_resolution(tmp_path, pair, "keep-local")
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert not (tmp_path / "notes.txt.forgesync-cloud").exists()

    _write(tmp_path, "combo.txt", "stale")
    _write(tmp_path, "combo.txt.forgesync-local", "mine")
    _write(tmp_path, "combo.txt.forgesync-cloud", "theirs")
    apply_resolution(tmp_path, discover_conflicts(tmp_path)[0], "keep-both")
    assert (tmp_path / "combo.txt").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "combo.txt.kept-cloud").read_text(encoding="utf-8") == "theirs"

    _write(tmp_path, "notes.txt.forgesync-local", "mine")
    _write(tmp_path, "notes.txt.forgesync-cloud", "theirs")
    _write(tmp_path, "notes.txt.kept-cloud", "previous")
    apply_resolution(tmp_path, discover_conflicts(tmp_path)[0], "keep-both")
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "notes.txt.kept-cloud").read_text(encoding="utf-8") == "previous"
    assert (tmp_path / "notes.txt.kept-cloud-1").read_text(encoding="utf-8") == "theirs"


def test_merge_text_writes_markers_and_refuses_binary(tmp_path: Path):
    _write(tmp_path, "notes.txt", "stale")
    _write(tmp_path, "notes.txt.forgesync-local", "mine")
    _write(tmp_path, "notes.txt.forgesync-cloud", "theirs")
    apply_resolution(tmp_path, discover_conflicts(tmp_path)[0], "merge-text")
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == merged_text("mine", "theirs")
    assert not (tmp_path / "notes.txt.forgesync-local").exists()
    assert not (tmp_path / "notes.txt.forgesync-cloud").exists()

    binary = tmp_path / "bin.dat.forgesync-local"
    binary.write_bytes(b"a\0b")
    (tmp_path / "bin.dat.forgesync-cloud").write_bytes(b"c\0d")
    with pytest.raises(ResolveError, match="Binary"):
        apply_resolution(tmp_path, discover_conflicts(tmp_path)[0], "merge-text")


def test_missing_side_and_escaped_paths_are_refused():
    only_cloud = ConflictPair(
        original="solo.txt",
        local=None,
        cloud=ConflictCopy("solo.txt.forgesync-cloud", "cloud", 1, 0),
    )
    with pytest.raises(ResolveError, match="local copy"):
        plan_resolution(only_cloud, "keep-local")
    with pytest.raises(ResolveError, match="both"):
        plan_resolution(only_cloud, "keep-both")
    with pytest.raises(ResolveError, match="Merge"):
        plan_resolution(only_cloud, "merge-text")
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


def test_panel_hex_preview_and_merge_button(qapp, tmp_path: Path):
    from PySide6.QtWidgets import QPushButton

    from forgesync.gui.conflicts_panel import ConflictsPanel
    from forgesync.models import SyncAccount, make_remote_name

    _write(tmp_path, "notes.txt.forgesync-local", "mine")
    _write(tmp_path, "notes.txt.forgesync-cloud", "theirs")
    (tmp_path / "bin.dat.forgesync-local").write_bytes(b"a\0b")
    (tmp_path / "bin.dat.forgesync-cloud").write_bytes(b"c\0d")
    account = SyncAccount(
        id="b" * 32,
        name="Notes",
        provider="drive",
        remote=make_remote_name("drive", "b" * 32),
        local_path=str(tmp_path),
    )
    panel = ConflictsPanel()
    panel.set_account(account)
    qapp.processEvents()
    labels = [child.text() for child in panel.findChildren(QPushButton)]
    assert "Merge as text" in labels
    assert panel.table.rowCount() == 2
    binary_row = next(row for row in range(panel.table.rowCount()) if panel.table.item(row, 0).text() == "bin.dat")
    panel.table.selectRow(binary_row)
    qapp.processEvents()
    assert "61 00 62" in panel.preview.toPlainText()


def test_open_and_bundled_rclone(tmp_path: Path, monkeypatch):
    opened = open_argv("https://example.test/auth", flatpak=True)
    assert opened is not None and opened[0] in {"gio", "xdg-open"}
    assert opened[-1] == "https://example.test/auth"
    assert open_argv("/tmp/notes.txt", flatpak=False) is None
    bundled = tmp_path / "rclone"
    bundled.write_text("#!/bin/sh\n", encoding="utf-8")
    bundled.chmod(0o755)
    monkeypatch.setattr("forgesync.rclone_cmd.BUNDLED_CANDIDATES", (str(bundled),))
    assert find_rclone("") == str(bundled)
    assert find_rclone(str(tmp_path / "missing")) is None
