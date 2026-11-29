from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol

from forgesync.activity import append_activity
from forgesync.logparse import conflict_subject, parse_line, report_from_output
from forgesync.models import Conflict, new_id
from forgesync.planner import PlanError, PlannedRun, plan_run
from forgesync.rclone_cmd import find_rclone
from forgesync.schedule import due_account_ids


class CommandRunner(Protocol):
    def running(self) -> bool: ...

    def start(
        self,
        argv: list[str],
        on_line: Callable[[str], None],
        on_exit: Callable[[int], None],
    ) -> None: ...

    def stop(self) -> None: ...


class SyncController:
    """Queue bisync runs one at a time and record what happened."""

    def __init__(self, store, runner: CommandRunner, *, clock: Callable[[], datetime] | None = None) -> None:
        self.store = store
        self.runner = runner
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.queue: list[tuple[str, str]] = []
        self.current: PlannedRun | None = None
        self.live_lines: list[str] = []
        self._stop_requested = False
        self._subscribers: list[Callable[..., None]] = []
        self.rclone_override: str | None = None
        self._follow_up: set[str] = set()
        self._running_follow_up = False

    def subscribe(self, callback: Callable[..., None]) -> None:
        self._subscribers.append(callback)

    def status_snapshot(self) -> dict:
        running_name = None
        running_id = None
        if self.current is not None:
            running_id = self.current.account_id
            account = self.store.get_account(running_id)
            running_name = account.name if account else None
        return {
            "paused": self.store.settings.paused,
            "running_account_id": running_id,
            "running_name": running_name,
            "queued": len(self.queue),
        }

    def pause(self) -> None:
        self.store.settings.paused = True
        self.store.save()
        self.queue.clear()
        self._follow_up.clear()
        self._stop_requested = self.runner.running()
        if self.runner.running():
            self.runner.stop()
        self._log_global("info", "Syncing paused")
        self._notify("paused")

    def resume(self) -> None:
        self.store.settings.paused = False
        self.store.save()
        self._log_global("info", "Syncing resumed")
        self._notify("resumed")

    def request(self, account_id: str, *, reason: str = "manual") -> bool:
        if self.store.settings.paused:
            return False
        account = self.store.get_account(account_id)
        if account is None or account.paused or not account.enabled:
            return False
        if reason == "manual" and not account.armed:
            account.armed = True
            self.store.replace_account(account)
        if reason != "manual" and not account.armed:
            return False
        if self.current is not None and self.current.account_id == account_id:
            if not self._running_follow_up:
                self._follow_up.add(account_id)
            return True
        if any(queued_id == account_id for queued_id, _reason in self.queue):
            return True
        self.queue.append((account_id, reason))
        self._pump()
        return True

    def request_all(self) -> None:
        if self.store.settings.paused:
            return
        for account in self.store.accounts:
            self.request(account.id, reason="manual")

    def tick(self) -> None:
        if self.store.settings.paused:
            return
        due = due_account_ids(
            self.store.accounts,
            now=self.clock(),
            interval_minutes=self.store.settings.sync_interval_minutes,
            global_pause=False,
            instant_sync=self.store.settings.instant_sync,
            remote_poll_seconds=self.store.settings.remote_poll_seconds,
        )
        for account_id in due:
            self.request(account_id, reason="periodic")

    def _pump(self) -> None:
        if self.runner.running() or self.current is not None:
            return
        if self.store.settings.paused or not self.queue:
            return
        account_id, reason = self.queue.pop(0)
        self._running_follow_up = False
        account = self.store.get_account(account_id)
        if account is None or account.paused or not account.enabled:
            self._pump()
            return
        rclone = self._resolve_rclone()
        if rclone is None:
            self._log(account, "error", "rclone is not installed")
            account.last_status = "error"
            account.last_message = "rclone is not installed"
            self.store.replace_account(account)
            self._notify("error")
            self._pump()
            return
        try:
            planned = plan_run(
                account,
                self.store.directory,
                rclone,
                self.store.settings,
                resync=True if reason == "repair" else None,
                reason=reason,
            )
        except PlanError as exc:
            account.last_status = "error"
            account.last_message = str(exc)
            self.store.replace_account(account)
            self._log(account, "error", str(exc))
            self._notify("error")
            self._pump()
            return
        self.current = planned
        self._running_follow_up = reason == "follow-up"
        if self._running_follow_up:
            self._follow_up.discard(account_id)
        self.live_lines = []
        account.last_status = "running"
        self.store.replace_account(account)
        detail = "Sync started"
        if planned.resync:
            detail += " (baseline repair: newer file wins where both copies differ)"
        self._log(account, "info", detail)
        self._notify("started")

        def on_line(line: str) -> None:
            self.live_lines.append(line)
            event = parse_line(line)
            current = self.store.get_account(account_id)
            if event is not None and event.kind == "conflict" and current is not None:
                self._record_conflict(current, event.message)
            self._notify("line", line=line)

        def on_exit(code: int) -> None:
            self._finish(account_id, code)

        self.runner.start(planned.argv, on_line, on_exit)

    def _finish(self, account_id: str, code: int) -> None:
        planned = self.current
        lines = list(self.live_lines)
        self.live_lines = []
        self.current = None
        account = self.store.get_account(account_id)
        stopped = self._stop_requested
        was_follow_up = self._running_follow_up
        self._stop_requested = False
        self._running_follow_up = False
        if account is None:
            self._follow_up.discard(account_id)
            self._pump()
            return
        if stopped:
            self._follow_up.discard(account_id)
            account.last_status = "idle"
            account.last_message = "Stopped because syncing was paused"
            self.store.replace_account(account)
            self._log(account, "warning", account.last_message)
            self._notify("finished")
            return
        report = report_from_output(lines, code)
        account.last_sync_at = self.clock().isoformat()
        account.last_message = report.summary
        if report.success:
            account.bootstrapped = True
            account.needs_resync = False
            if planned is not None:
                account.filters_hash = planned.filters_hash
            account.last_status = "conflict" if report.conflicts else "ok"
            level = "conflict" if report.conflicts else "success"
        else:
            account.last_status = "needs_resync" if report.needs_resync else "error"
            if report.needs_resync:
                account.needs_resync = True
            level = "error"
        self.store.replace_account(account)
        self._log(account, level, report.summary)
        self._notify("finished")
        if account_id in self._follow_up and not was_follow_up and not self.store.settings.paused:
            self._follow_up.discard(account_id)
            if not any(queued_id == account_id for queued_id, _reason in self.queue):
                self.queue.append((account_id, "follow-up"))
        else:
            self._follow_up.discard(account_id)
        self._pump()

    def _record_conflict(self, account, message: str) -> None:
        subject = conflict_subject(message)
        self.store.add_conflict(
            Conflict(
                id=new_id(),
                account_id=account.id,
                account_name=account.name,
                subject=subject,
                message=message,
                time=self.clock().isoformat(),
            )
        )
        self._log(account, "conflict", f"Both copies kept for {subject}")

    def _log(self, account, level: str, message: str) -> None:
        append_activity(
            self.store.directory,
            {
                "time": self.clock().isoformat(),
                "level": level,
                "account_id": account.id,
                "account_name": account.name,
                "message": message,
            },
            max_entries=self.store.settings.max_log_entries,
        )

    def _log_global(self, level: str, message: str) -> None:
        append_activity(
            self.store.directory,
            {
                "time": self.clock().isoformat(),
                "level": level,
                "account_id": "",
                "account_name": "ForgeSync",
                "message": message,
            },
            max_entries=self.store.settings.max_log_entries,
        )

    def busy_for(self, account_id: str) -> bool:
        if self.current is not None and self.current.account_id == account_id:
            return True
        return any(queued_id == account_id for queued_id, _reason in self.queue)

    def _resolve_rclone(self) -> str | None:
        if self.rclone_override is not None:
            return self.rclone_override or None
        return find_rclone(self.store.settings.rclone_path)

    def _notify(self, event: str, **payload) -> None:
        for callback in list(self._subscribers):
            callback(event, payload)
