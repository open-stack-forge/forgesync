from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from forgesync.filters import filter_lines, filters_digest
from forgesync.models import Settings, SyncAccount
from forgesync.rclone_cmd import build_bisync_command


class PlanError(Exception):
    """The account cannot be synced until the user changes something."""


@dataclass
class PlannedRun:
    account_id: str
    argv: list[str]
    resync: bool
    filters_hash: str
    reason: str


def plan_run(
    account: SyncAccount,
    config_directory: Path,
    rclone: str,
    settings: Settings | None = None,
    *,
    resync: bool | None = None,
    reason: str = "manual",
) -> PlannedRun:
    if not account.local_path:
        raise PlanError("Choose a local folder")
    local = Path(account.local_path)
    local.mkdir(parents=True, exist_ok=True)
    if account.sync_entire_drive:
        lines: list[str] = []
    else:
        if not account.selected_paths:
            raise PlanError("Choose at least one remote folder, or sync the entire drive")
        lines = filter_lines(account.selected_paths)
    digest = filters_digest(lines)
    if resync is True:
        do_resync = True
    elif resync is False:
        do_resync = False
    else:
        do_resync = (not account.bootstrapped) or account.needs_resync or account.filters_hash != digest
    work = Path(config_directory) / "work" / account.id
    work.mkdir(parents=True, exist_ok=True)
    filters_path = work / "filters.txt"
    filters_arg: str | None
    if lines:
        filters_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        filters_arg = str(filters_path)
    else:
        if filters_path.exists():
            filters_path.unlink()
        filters_arg = None
    bwlimit = settings.bwlimit if settings is not None else ""
    argv = build_bisync_command(
        rclone,
        str(local),
        account.remote,
        provider=account.provider,
        resync=do_resync,
        workdir=str(work),
        filters_file=filters_arg,
        bwlimit=bwlimit,
    )
    return PlannedRun(
        account_id=account.id,
        argv=argv,
        resync=do_resync,
        filters_hash=digest,
        reason=reason,
    )
