from pathlib import Path

from forgesync.gui.jobs import bisync_rpc_params
from forgesync.rclone_configfile import delete_remote, dump_remotes, write_remote
from forgesync.rclone_ops import create_drive_remote


def test_write_and_dump_remote(tmp_path: Path, monkeypatch):
    conf = tmp_path / "rclone.conf"
    monkeypatch.setenv("RCLONE_CONFIG", str(conf))
    write_remote("forgesync_drive_test", {"type": "drive", "token": '{"access_token":"t"}', "config_is_local": "false"})
    dumped = dump_remotes()
    assert dumped["forgesync_drive_test"]["type"] == "drive"
    assert "access_token" in dumped["forgesync_drive_test"]["token"]
    delete_remote("forgesync_drive_test")
    assert "forgesync_drive_test" not in dump_remotes()


def test_create_drive_falls_back_to_ini(tmp_path: Path, monkeypatch):
    conf = tmp_path / "rclone.conf"
    monkeypatch.setenv("RCLONE_CONFIG", str(conf))
    monkeypatch.setattr("forgesync.rclone_ops.available", lambda: False)
    monkeypatch.setattr("forgesync.rclone_ops.find_rclone", lambda: None)
    how = create_drive_remote("forgesync_gdrive_ini", '{"access_token":"t","refresh_token":"r"}')
    assert how == "ini"
    dumped = dump_remotes()
    assert dumped["forgesync_gdrive_ini"]["config_is_local"] == "false"
    assert dumped["forgesync_gdrive_ini"]["scope"] == "drive"


def test_bisync_argv_maps_to_rpc():
    params = bisync_rpc_params(
        [
            "rclone",
            "bisync",
            "/data/notes",
            "remote:",
            "--workdir",
            "/work",
            "--resync-mode",
            "newer",
            "--drive-skip-gdocs",
            "--filters-file",
            "/work/filters.txt",
        ]
    )
    assert params["path1"] == "/data/notes"
    assert params["path2"] == "remote:"
    assert params["resync"] is True
    assert params["resyncMode"] == "newer"
    assert params["filtersFile"] == "/work/filters.txt"
    assert params["_config"]["DriveSkipGdocs"] is True
    assert params["_async"] is True
