import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from forgesync.config import Store
from forgesync.controller import SyncController
from forgesync.gui.theme import resolve_theme
from forgesync.instant import Debouncer, should_ignore_watch_path
from forgesync.localwatch import FolderWatch
from forgesync.models import MicrosoftIdentity, Settings, SyncAccount, make_remote_name
from forgesync.present import relative_time
from forgesync.schedule import due_account_ids


ACCOUNT = "b" * 32
IDENT = "a" * 32


def test_rclone_partials_are_ignored_and_real_files_are_not():
    assert should_ignore_watch_path("/sync/notes.txt.partial")
    assert should_ignore_watch_path("/sync/notes.txt.a1b2c3.partial")
    assert should_ignore_watch_path("/sync/.rclone-tmp-123")
    assert should_ignore_watch_path("/sync/.rclone/cache/file")
    assert should_ignore_watch_path("/sync/notes.txt~")
    assert should_ignore_watch_path("/sync/.notes.txt.swp")
    assert should_ignore_watch_path("/sync/~$budget.xlsx")
    assert should_ignore_watch_path("/sync/.~lock.notes.docx#")
    assert should_ignore_watch_path("/sync/#notes.txt#")
    assert should_ignore_watch_path("/sync/notes.bak")
    assert not should_ignore_watch_path("/sync/notes.txt")
    assert not should_ignore_watch_path("/sync/notes.txt.forgesync-local")
    assert not should_ignore_watch_path("/sync/notes.txt.forgesync-cloud")


def test_debounce_waits_for_a_quiet_interval():
    debouncer = Debouncer(3)
    debouncer.push("acct", 10)
    debouncer.push("acct", 12)
    assert debouncer.ready(14) == []
    assert debouncer.ready(15) == ["acct"]
    assert debouncer.ready(20) == []


def test_remote_poll_is_shorter_than_the_slow_interval():
    now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    account = SyncAccount(
        id=ACCOUNT,
        name="Notes",
        provider="drive",
        remote="forgesync_gdrive_bbbbbbbb",
        local_path="/data/notes",
        armed=True,
        last_sync_at=(now - timedelta(seconds=61)).isoformat(),
    )
    assert due_account_ids(
        [account],
        now=now,
        interval_minutes=15,
        global_pause=False,
        instant_sync=True,
        remote_poll_seconds=60,
    ) == [ACCOUNT]
    assert due_account_ids(
        [account],
        now=now,
        interval_minutes=15,
        global_pause=False,
        instant_sync=False,
        remote_poll_seconds=60,
    ) == []
    fresh = SyncAccount(
        id=ACCOUNT,
        name="Notes",
        provider="drive",
        remote="forgesync_gdrive_bbbbbbbb",
        local_path="/data/notes",
        armed=True,
        last_sync_at=(now - timedelta(seconds=20)).isoformat(),
    )
    assert due_account_ids(
        [fresh],
        now=now,
        interval_minutes=15,
        global_pause=False,
        instant_sync=True,
        remote_poll_seconds=60,
    ) == []


def test_one_follow_up_is_queued_and_a_second_is_not(tmp_path: Path):
    binary = tmp_path / "rclone"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    store = Store(tmp_path / "config")
    store.settings.rclone_path = str(binary)
    store.settings.instant_sync = True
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
            armed=True,
        )
    )

    class Runner:
        def __init__(self) -> None:
            self.argv = []
            self._running = False
            self._on_exit = None

        def running(self) -> bool:
            return self._running

        def start(self, argv, on_line, on_exit) -> None:
            self.argv.append(argv)
            self._running = True
            self._on_exit = on_exit

        def stop(self) -> None:
            self._running = False

        def finish(self, code: int) -> None:
            self._running = False
            callback = self._on_exit
            self._on_exit = None
            callback(code)

    runner = Runner()
    controller = SyncController(store, runner, clock=lambda: datetime(2026, 11, 29, tzinfo=timezone.utc))
    assert controller.request(ACCOUNT, reason="manual")
    assert len(runner.argv) == 1
    assert controller.request(ACCOUNT, reason="local") is True
    assert len(runner.argv) == 1
    runner.finish(0)
    assert len(runner.argv) == 2
    assert controller.request(ACCOUNT, reason="local") is True
    runner.finish(0)
    assert len(runner.argv) == 2
    assert store.settings.instant_sync is True
    assert Settings().remote_poll_seconds == 60
    assert Settings().theme == "system"


def test_watch_reports_a_real_file_and_skips_partials(tmp_path: Path):
    seen: list[str] = []
    watch = FolderWatch(lambda account_id, path: seen.append(path), polling=True)
    watch.replace({"acct": str(tmp_path)})
    try:
        (tmp_path / "notes.txt.partial").write_text("temp", encoding="utf-8")
        (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
        deadline = time.time() + 4
        while time.time() < deadline and not any(path.endswith("notes.txt") for path in seen):
            time.sleep(0.05)
    finally:
        watch.stop()
    assert any(path.endswith("notes.txt") and not path.endswith(".partial") for path in seen)
    assert not any(path.endswith(".partial") for path in seen)


def test_theme_and_relative_time(monkeypatch):
    from forgesync.app import quiet_portal_logs
    from forgesync.gui.theme import session_bus_available, system_is_dark

    assert resolve_theme("system", system_dark=True) == "dark"
    assert resolve_theme("system", system_dark=False) == "light"
    assert resolve_theme("light", system_dark=True) == "light"
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.delenv("QT_LOGGING_RULES", raising=False)
    assert session_bus_available() is False
    assert system_is_dark() is False
    quiet_portal_logs()
    assert "xdgdesktopportal=false" in os.environ.get("QT_LOGGING_RULES", "")
    now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    assert relative_time(now, now) == "just now"
    assert relative_time(now - timedelta(minutes=4), now) == "4 min ago"
    assert relative_time(now - timedelta(days=2), now) == "2 days ago"
