from __future__ import annotations

import json
import os
from pathlib import Path

from forgesync.models import (
    Conflict,
    ConfigError,
    MicrosoftIdentity,
    Settings,
    SyncAccount,
    assert_id,
)
from forgesync.paths import config_dir


class Store:
    """JSON configuration stored under the ForgeSync config directory."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = Path(directory) if directory is not None else config_dir()
        self.settings = Settings()
        self.identities: list[MicrosoftIdentity] = []
        self.accounts: list[SyncAccount] = []
        self.conflicts: list[Conflict] = []

    @property
    def path(self) -> Path:
        return self.directory / "config.json"

    def load(self) -> None:
        if not self.path.exists():
            self.settings = Settings()
            self.identities = []
            self.accounts = []
            self.conflicts = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Configuration file is not valid JSON: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError("Configuration file must be a JSON object")
        version = raw.get("version")
        if version != 1:
            raise ConfigError("Unsupported configuration version")
        self.settings = Settings.from_dict(raw.get("settings") or {})
        identities = raw.get("identities") or []
        accounts = raw.get("accounts") or []
        conflicts = raw.get("conflicts") or []
        if not isinstance(identities, list) or not isinstance(accounts, list) or not isinstance(conflicts, list):
            raise ConfigError("Configuration lists are invalid")
        self.identities = [MicrosoftIdentity.from_dict(item) for item in identities]
        self.accounts = [SyncAccount.from_dict(item) for item in accounts]
        self.conflicts = [Conflict.from_dict(item) for item in conflicts]
        self._assert_unique()
        self._assert_identity_links()

    def save(self) -> None:
        self._assert_unique()
        self._assert_identity_links()
        payload = {
            "version": 1,
            "settings": self.settings.to_dict(),
            "identities": [item.to_dict() for item in self.identities],
            "accounts": [item.to_dict() for item in self.accounts],
            "conflicts": [item.to_dict() for item in self.conflicts],
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        _atomic_write(self.path, text)

    def add_identity(self, identity: MicrosoftIdentity, *, save: bool = True) -> None:
        if any(item.id == identity.id for item in self.identities):
            raise ConfigError("That sign-in already exists")
        self.identities.append(identity)
        if save:
            self.save()

    def add_account(self, account: SyncAccount, *, save: bool = True) -> None:
        self._validate_new_account(account)
        self.accounts.append(account)
        if save:
            self.save()

    def replace_account(self, account: SyncAccount) -> None:
        self._validate_new_account(account, replacing=account.id)
        for index, current in enumerate(self.accounts):
            if current.id == account.id:
                self.accounts[index] = account
                self.save()
                return
        raise ConfigError("Account not found")

    def remove_account(self, account_id: str) -> SyncAccount:
        kept: list[SyncAccount] = []
        removed: SyncAccount | None = None
        for account in self.accounts:
            if account.id == account_id:
                removed = account
            else:
                kept.append(account)
        if removed is None:
            raise ConfigError("Account not found")
        self.accounts = kept
        self.conflicts = [item for item in self.conflicts if item.account_id != account_id]
        if removed.identity_id and not any(item.identity_id == removed.identity_id for item in self.accounts):
            self.identities = [item for item in self.identities if item.id != removed.identity_id]
        elif removed.identity_id:
            self._retarget_anchor(removed.identity_id, removed.remote)
        self.save()
        return removed

    def get_account(self, account_id: str) -> SyncAccount | None:
        for account in self.accounts:
            if account.id == account_id:
                return account
        return None

    def identity(self, identity_id: str) -> MicrosoftIdentity | None:
        for item in self.identities:
            if item.id == identity_id:
                return item
        return None

    def accounts_for_identity(self, identity_id: str) -> list[SyncAccount]:
        return [account for account in self.accounts if account.identity_id == identity_id]

    def acknowledge_conflict(self, conflict_id: str) -> None:
        for item in self.conflicts:
            if item.id == conflict_id:
                item.acknowledged = True
                self.save()
                return
        raise ConfigError("Conflict not found")

    def add_conflict(self, conflict: Conflict) -> None:
        for existing in self.conflicts:
            if (
                existing.account_id == conflict.account_id
                and existing.subject == conflict.subject
                and not existing.acknowledged
            ):
                return
        self.conflicts.append(conflict)
        if len(self.conflicts) > 200:
            acknowledged = [item for item in self.conflicts if item.acknowledged]
            open_items = [item for item in self.conflicts if not item.acknowledged]
            overflow = len(self.conflicts) - 200
            if len(acknowledged) >= overflow:
                acknowledged = acknowledged[overflow:]
            else:
                drop = overflow - len(acknowledged)
                acknowledged = []
                open_items = open_items[drop:]
            self.conflicts = acknowledged + open_items
        self.save()

    def _retarget_anchor(self, identity_id: str, removed_remote: str) -> None:
        identity = self.identity(identity_id)
        if identity is None or identity.anchor_remote != removed_remote:
            return
        remaining = self.accounts_for_identity(identity_id)
        if remaining:
            identity.anchor_remote = remaining[0].remote

    def _validate_new_account(self, account: SyncAccount, *, replacing: str | None = None) -> None:
        assert_id(account.id)
        if account.identity_id:
            assert_id(account.identity_id)
        others = [item for item in self.accounts if item.id != replacing]
        if any(item.id == account.id for item in others):
            raise ConfigError("Account id already exists")
        if any(item.remote == account.remote for item in others):
            raise ConfigError("rclone remote name already exists")
        if any(os.path.normpath(item.local_path) == os.path.normpath(account.local_path) for item in others):
            raise ConfigError("That local folder is already used by another account")
        if account.provider == "onedrive":
            if self.identity(account.identity_id) is None and not self._identity_pending(account.identity_id):
                raise ConfigError("Microsoft sign-in was not found")
            for item in others:
                if item.identity_id == account.identity_id and item.drive_id == account.drive_id:
                    raise ConfigError("That drive is already set up for this sign-in")

    def _identity_pending(self, identity_id: str) -> bool:
        return any(item.id == identity_id for item in self.identities)

    def _assert_unique(self) -> None:
        ids = [item.id for item in self.accounts]
        if len(ids) != len(set(ids)):
            raise ConfigError("Duplicate account id")
        remotes = [item.remote for item in self.accounts]
        if len(remotes) != len(set(remotes)):
            raise ConfigError("Duplicate rclone remote name")
        folders = [os.path.normpath(item.local_path) for item in self.accounts]
        if len(folders) != len(set(folders)):
            raise ConfigError("Two accounts use the same local folder")
        seen: set[tuple[str, str]] = set()
        for account in self.accounts:
            if account.provider != "onedrive":
                continue
            key = (account.identity_id, account.drive_id)
            if key in seen:
                raise ConfigError("Duplicate drive for one Microsoft sign-in")
            seen.add(key)

    def _assert_identity_links(self) -> None:
        known = {item.id for item in self.identities}
        for account in self.accounts:
            if account.provider == "onedrive" and account.identity_id not in known:
                raise ConfigError("Account refers to a missing Microsoft sign-in")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    temporary = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    os.chmod(path, 0o600)
