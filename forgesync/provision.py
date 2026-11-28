from __future__ import annotations

from collections.abc import Callable

from forgesync.graph import LibrarySelection
from forgesync.models import (
    ConfigError,
    SyncAccount,
    assert_id,
    make_remote_name,
    new_id,
    normalize_drive_id,
    normalize_drive_type,
    normalize_local_path,
    normalize_name,
    normalize_tenant_url,
)
from forgesync.rclone_cmd import build_drive_config_create, build_onedrive_config_create


def assemble_google_account(
    *,
    name: str,
    local_path: str,
    armed: bool,
    id_factory: Callable[[], str] | None = None,
) -> SyncAccount:
    account_id = (id_factory or new_id)()
    return SyncAccount(
        id=account_id,
        name=normalize_name(name),
        provider="drive",
        remote=make_remote_name("drive", account_id),
        local_path=normalize_local_path(local_path),
        sync_entire_drive=True,
        armed=armed,
    )


def assemble_microsoft_accounts(
    *,
    identity_id: str,
    picks: list[LibrarySelection],
    names: dict[str, str],
    local_paths: dict[str, str],
    armed: bool,
    id_factory: Callable[[], str] | None = None,
) -> list[SyncAccount]:
    """Build one sync entry per drive or SharePoint library.

    Entries share ``identity_id`` and each receives its own remote, drive id,
    and local folder.
    """

    if not picks:
        raise ConfigError("Choose at least one drive or library")
    identity_id = assert_id(identity_id)
    factory = id_factory or new_id
    seen_drives: set[str] = set()
    seen_paths: set[str] = set()
    accounts: list[SyncAccount] = []
    for pick in picks:
        drive_type = normalize_drive_type(pick.drive_type)
        drive_id = normalize_drive_id(pick.drive_id)
        if drive_id in seen_drives:
            raise ConfigError("That drive was selected twice")
        seen_drives.add(drive_id)
        local_path = normalize_local_path(local_paths.get(drive_id, ""))
        if local_path in seen_paths:
            raise ConfigError("Each library needs its own local folder")
        seen_paths.add(local_path)
        display = names.get(drive_id) or pick.library_name or pick.site_name or "Microsoft"
        account_id = factory()
        accounts.append(
            SyncAccount(
                id=account_id,
                name=normalize_name(display),
                provider="onedrive",
                remote=make_remote_name("onedrive", account_id),
                local_path=local_path,
                sync_entire_drive=True,
                drive_type=drive_type,
                drive_id=drive_id,
                site_id=pick.site_id,
                site_name=pick.site_name,
                site_url=pick.site_url,
                library_name=pick.library_name,
                tenant_url=normalize_tenant_url(pick.tenant_url),
                identity_id=identity_id,
                armed=armed,
            )
        )
    return accounts


def google_provision_command(
    rclone: str,
    account: SyncAccount,
    token: str,
    *,
    client_id: str = "",
    client_secret: str = "",
) -> list[str]:
    return build_drive_config_create(
        rclone,
        account.remote,
        token,
        client_id=client_id,
        client_secret=client_secret,
    )


def onedrive_provision_commands(
    rclone: str,
    accounts: list[SyncAccount],
    token: str,
    *,
    client_id: str = "",
    client_secret: str = "",
) -> list[list[str]]:
    return [
        build_onedrive_config_create(
            rclone,
            account.remote,
            token,
            drive_id=account.drive_id,
            drive_type=account.drive_type,
            client_id=client_id,
            client_secret=client_secret,
            tenant_url=account.tenant_url,
        )
        for account in accounts
    ]
