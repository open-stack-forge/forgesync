from __future__ import annotations

from datetime import datetime, timedelta, timezone

from forgesync.models import SyncAccount


def parse_iso(value: str) -> datetime:
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def due_account_ids(
    accounts: list[SyncAccount],
    *,
    now: datetime,
    interval_minutes: int,
    global_pause: bool,
    instant_sync: bool = False,
    remote_poll_seconds: int = 60,
) -> list[str]:
    """Return armed accounts whose periodic sync is due.

    Accounts stay idle until the user runs the first sync, which arms them.
    With instant sync, the window is the short remote poll instead of the slow interval.
    """

    if global_pause:
        return []
    if instant_sync:
        if remote_poll_seconds <= 0:
            return []
        window = timedelta(seconds=remote_poll_seconds)
    else:
        if interval_minutes <= 0:
            return []
        window = timedelta(minutes=interval_minutes)
    due: list[str] = []
    for account in accounts:
        if not account.enabled or account.paused or not account.armed:
            continue
        if not account.last_sync_at:
            due.append(account.id)
            continue
        try:
            last = parse_iso(account.last_sync_at)
        except ValueError:
            due.append(account.id)
            continue
        if now - last >= window:
            due.append(account.id)
    return due
