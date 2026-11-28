from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from forgesync.models import SyncAccount
from forgesync.schedule import parse_iso


def provider_label(account: SyncAccount) -> str:
    if account.provider == "drive":
        return "Google Drive"
    if account.drive_type == "personal":
        return "OneDrive"
    if account.drive_type == "business":
        return "OneDrive for Business"
    if account.drive_type == "documentLibrary":
        return "SharePoint"
    return "Microsoft"


def status_label(account: SyncAccount) -> str:
    if account.paused:
        return "paused"
    return {
        "never": "not synced yet",
        "ok": "up to date",
        "error": "needs attention",
        "conflict": "conflicts",
        "needs_resync": "repair needed",
        "running": "syncing",
        "idle": "idle",
    }.get(account.last_status, account.last_status or "idle")


def account_subtitle(account: SyncAccount) -> str:
    return f"{provider_label(account)} · {status_label(account)}"


def describe_status(
    *,
    rclone_ok: bool,
    paused: bool,
    running_name: str | None,
    conflict_count: int,
) -> str:
    if not rclone_ok:
        return "rclone is not installed"
    if paused:
        return "Syncing is paused"
    if running_name:
        return f"Syncing {running_name}"
    if conflict_count:
        noun = "conflict" if conflict_count == 1 else "conflicts"
        return f"{conflict_count} {noun} to review"
    return "Idle"


def next_sync_phrase(
    account: SyncAccount | None,
    *,
    now: datetime,
    interval_minutes: int,
    paused: bool,
    running_name: str | None,
) -> str:
    if not rclone_phrase_ready(paused=paused, running_name=running_name):
        if paused:
            return "Syncing is paused"
        if running_name:
            return f"Syncing {running_name}"
    if account is None:
        return "No account selected"
    if not account.armed:
        return "The first sync starts when you choose Sync now"
    if not account.last_sync_at:
        return "Waiting for the first sync"
    try:
        last = parse_iso(account.last_sync_at)
    except ValueError:
        return "Sync is due"
    nxt = last + timedelta(minutes=interval_minutes)
    if nxt <= now:
        return "Sync is due"
    minutes = max(1, int((nxt - now).total_seconds() // 60))
    return f"Next sync in {minutes} min"


def rclone_phrase_ready(*, paused: bool, running_name: str | None) -> bool:
    return not paused and not running_name


def suggested_local_folder(name: str, disambiguator: str = "") -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in " -_" else " " for ch in name)
    cleaned = " ".join(cleaned.split()) or "Library"
    if disambiguator:
        cleaned = f"{cleaned} {disambiguator[-4:]}"
    return str(Path.home() / "ForgeSync" / cleaned)
