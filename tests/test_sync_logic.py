from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from forgesync.activity import append_activity, format_activity, read_activity
from forgesync.autostart import apply_autostart, render_autostart
from forgesync.config import Store
from forgesync.controller import SyncController
from forgesync.filters import filter_lines, filters_digest, with_sharepoint_backup_exclusion
from forgesync.install_hint import rclone_guidance, suggested_install_command
from forgesync.logparse import conflict_subject, push_stream, report_from_output
from forgesync.models import MicrosoftIdentity, SyncAccount, make_remote_name
from forgesync.planner import PlanError, plan_run
from forgesync.present import account_subtitle, describe_status, next_sync_phrase, provider_label
from forgesync.schedule import due_account_ids
from forgesync.selection import normalize_selection, with_check, with_uncheck
from forgesync.tray_menu import tray_menu_spec


IDENT = "a" * 32
ACCOUNT = "b" * 32


class FakeRunner:
    def __init__(self) -> None:
        self.argv = []
        self._running = False
        self._on_line = None
        self._on_exit = None

    def running(self) -> bool:
        return self._running

    def start(self, argv, on_line, on_exit) -> None:
        self.argv.append(list(argv))
        self._running = True
        self._on_line = on_line
        self._on_exit = on_exit

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        callback = self._on_exit
        self._on_line = None
        self._on_exit = None
        if callback:
            callback(-15)

    def finish(self, code: int, lines: list[str]) -> None:
        self._running = False
        on_line = self._on_line
        on_exit = self._on_exit
        self._on_line = None
        self._on_exit = None
        for line in lines:
            on_line(line)
        on_exit(code)


def _store(tmp_path: Path) -> Store:
    binary = tmp_path / "rclone"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    store = Store(tmp_path / "config")
    store.settings.rclone_path = str(binary)
    store.add_identity(
        MicrosoftIdentity(id=IDENT, label="Ada", anchor_remote=make_remote_name("onedrive", ACCOUNT)),
        save=False,
    )
    store.add_account(
        SyncAccount(
            id=ACCOUNT,
            name="Falcon library",
            provider="onedrive",
            remote=make_remote_name("onedrive", ACCOUNT),
            local_path=str(tmp_path / "library"),
            drive_type="documentLibrary",
            drive_id="b!library",
            identity_id=IDENT,
            site_name="Project Falcon",
            library_name="Specifications",
        )
    )
    return store


def test_filters_and_selection_cover_a_nested_folder():
    lines = filter_lines(["Work/Active"])
    assert lines == ["+ /Work/", "+ /Work/Active/", "+ /Work/Active/**", "- *"]
    assert with_sharepoint_backup_exclusion([]) == ["- /.forgesync-backup/**"]
    assert with_sharepoint_backup_exclusion(lines)[-2:] == ["- /.forgesync-backup/**", "- *"]
    assert normalize_selection(["Work/Active", "Work"]) == ["Work"]
    selected = with_check(["Notes"], "Work")
    assert with_uncheck(selected, "Notes") == ["Work"]
    assert filters_digest(lines) == filters_digest(list(lines))


def test_planner_uses_resync_then_conflict_suffixes(tmp_path: Path):
    store = _store(tmp_path)
    account = store.accounts[0]
    first = plan_run(account, store.directory, store.settings.rclone_path, store.settings)
    assert first.resync is True
    assert "--resync-mode" in first.argv
    assert "--drive-skip-gdocs" not in first.argv
    assert "--backup-dir1" in first.argv
    assert first.argv[first.argv.index("--backup-dir2") + 1].endswith(":.forgesync-backup")
    backup_filter = (store.directory / "work" / account.id / "filters.txt").read_text(encoding="utf-8")
    assert "- /.forgesync-backup/**" in backup_filter
    account.bootstrapped = True
    account.filters_hash = first.filters_hash
    account.sync_entire_drive = False
    account.selected_paths = ["Specifications"]
    second = plan_run(account, store.directory, store.settings.rclone_path, store.settings)
    assert second.resync is True
    text = (store.directory / "work" / account.id / "filters.txt").read_text(encoding="utf-8")
    assert "+ /Specifications/**" in text
    account.filters_hash = second.filters_hash
    account.needs_resync = False
    steady = plan_run(account, store.directory, store.settings.rclone_path, store.settings)
    assert steady.resync is False
    assert "forgesync-local,forgesync-cloud" in steady.argv
    account.sync_entire_drive = False
    account.selected_paths = []
    with pytest.raises(PlanError):
        plan_run(account, store.directory, store.settings.rclone_path, store.settings, resync=False)


def test_log_report_finds_success_conflicts_and_resync():
    buffer, lines = push_stream("", "INFO  : partial")
    buffer, more = push_stream(buffer, " line\nERROR : Bisync aborted. Must run --resync to recover.\n")
    assert lines == []
    assert "partial line" in more[0]
    success = report_from_output(
        [
            'NOTICE : Conflict: notes/todo.txt',
            "INFO  : docs/a.txt: Copied (new)",
            '{"level":"info","msg":"Bisync successful","time":"2026-11-28T12:00:00Z"}',
        ],
        0,
    )
    assert success.success
    assert success.conflicts == ["notes/todo.txt"]
    assert success.transferred == 1
    assert conflict_subject("notes/todo.txt: conflict: modified on both sides") == "notes/todo.txt"
    failed = report_from_output(
        ["ERROR : Bisync aborted. Must run --resync to recover."],
        1,
    )
    assert not failed.success
    assert failed.needs_resync


def test_schedule_waits_for_the_first_manual_sync():
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    account = SyncAccount(
        id=ACCOUNT,
        name="Notes",
        provider="drive",
        remote="forgesync_gdrive_bbbbbbbb",
        local_path="/data/notes",
        armed=False,
    )
    assert due_account_ids([account], now=now, interval_minutes=15, global_pause=False) == []
    account.armed = True
    assert due_account_ids([account], now=now, interval_minutes=15, global_pause=False) == [ACCOUNT]
    account.last_sync_at = (now - timedelta(minutes=5)).isoformat()
    assert due_account_ids([account], now=now, interval_minutes=15, global_pause=False) == []
    account.last_sync_at = (now - timedelta(minutes=16)).isoformat()
    assert due_account_ids([account], now=now, interval_minutes=15, global_pause=False) == [ACCOUNT]
    account.paused = True
    assert due_account_ids([account], now=now, interval_minutes=15, global_pause=False) == []
    account.paused = False
    assert due_account_ids([account], now=now, interval_minutes=15, global_pause=True) == []


def test_controller_runs_bisync_and_records_a_conflict(tmp_path: Path):
    store = _store(tmp_path)
    runner = FakeRunner()
    clock = {"now": datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)}
    controller = SyncController(store, runner, clock=lambda: clock["now"])
    assert controller.request(ACCOUNT, reason="manual")
    assert runner.argv[0][1] == "bisync"
    assert "--resync-mode" in runner.argv[0]
    assert store.accounts[0].remote + ":" in runner.argv[0]
    runner.finish(
        0,
        [
            "NOTICE : Conflict: Specifications/draft.txt",
            "INFO  : Bisync successful",
        ],
    )
    account = store.get_account(ACCOUNT)
    assert account.bootstrapped
    assert account.last_status == "conflict"
    assert store.conflicts[0].subject == "Specifications/draft.txt"
    assert any(event["level"] == "conflict" for event in read_activity(store.directory))
    clock["now"] = clock["now"] + timedelta(minutes=1)
    controller.request(ACCOUNT, reason="manual")
    assert "forgesync-local,forgesync-cloud" in runner.argv[-1]
    runner.finish(0, ["INFO  : Bisync successful"])
    controller.pause()
    assert store.settings.paused
    assert controller.request(ACCOUNT, reason="manual") is False


def test_activity_autostart_and_wording(tmp_path, monkeypatch):
    for index in range(5):
        append_activity(tmp_path, {"time": f"2026-11-28T12:0{index}:00+00:00", "level": "info", "message": str(index)}, max_entries=3)
    rows = read_activity(tmp_path)
    assert [row["message"] for row in rows] == ["2", "3", "4"]
    rendered = format_activity({"time": "2026-11-28T12:04:00+00:00", "level": "success", "account_name": "Falcon", "message": "Sync finished"})
    assert "12:04" in rendered and "Falcon" in rendered
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    text = render_autostart("forgesync --minimized")
    assert "Name=ForgeSync" in text
    assert "Exec=forgesync --minimized" in text
    path = apply_autostart(True, "forgesync --minimized")
    assert path.is_file()
    apply_autostart(False)
    assert not path.exists()
    ubuntu = 'ID=ubuntu\nID_LIKE=debian\n'
    fedora = 'ID=fedora\n'
    arch = 'ID=arch\n'
    assert suggested_install_command(ubuntu).startswith("sudo apt")
    assert "dnf" in suggested_install_command(fedora)
    assert "pacman" in suggested_install_command(arch)
    missing = rclone_guidance(found=False, os_release=ubuntu)
    assert "rclone" in missing and "1.66" in missing
    account = SyncAccount(
        id=ACCOUNT,
        name="Falcon library",
        provider="onedrive",
        remote=make_remote_name("onedrive", ACCOUNT),
        local_path="/data/library",
        drive_type="documentLibrary",
        drive_id="b!library",
        identity_id=IDENT,
        last_status="ok",
    )
    assert provider_label(account) == "SharePoint"
    account.drive_type = "business"
    assert provider_label(account) == "OneDrive for Business"
    account.drive_type = "personal"
    assert "OneDrive" in provider_label(account)
    assert "paused" in describe_status(rclone_ok=True, paused=True, running_name=None, conflict_count=0)
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    phrase = next_sync_phrase(account, now=now, interval_minutes=15, paused=False, running_name=None)
    assert "Sync now" in phrase
    assert "SharePoint" in account_subtitle(
        SyncAccount(
            id=ACCOUNT,
            name="Falcon",
            provider="onedrive",
            remote=make_remote_name("onedrive", ACCOUNT),
            local_path="/data/library",
            drive_type="documentLibrary",
            drive_id="b!x",
            identity_id=IDENT,
            last_status="ok",
        )
    )


def test_tray_menu_has_status_pause_folder_and_quit():
    paused = tray_menu_spec("Syncing is paused", True, [], [])
    by_id = {node.id: node for node in paused}
    assert by_id["pause"].text == "Resume syncing"
    assert by_id["quit"].text == "Quit"
    assert by_id["show"].text == "Show ForgeSync"
    assert by_id["recent"].children[0].text == "No activity yet"
    running = tray_menu_spec("Idle", False, ["12:04  success  Falcon  Sync finished"], [("abc", "Falcon library")])
    labels = {node.id: node.text for node in running}
    assert labels["pause"] == "Pause syncing"
    assert labels["open"] == "Open local folder"
    assert running[-1].id == "quit"
