from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass, field

DRIVE_TYPES = ("personal", "business", "documentLibrary")
_DRIVE_ALIASES = {
    "personal": "personal",
    "business": "business",
    "documentlibrary": "documentLibrary",
    "document_library": "documentLibrary",
    "sharepoint": "documentLibrary",
}
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class ConfigError(Exception):
    """Invalid ForgeSync configuration or user input."""


def new_id() -> str:
    return uuid.uuid4().hex


def assert_id(value: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ConfigError("Invalid id")
    return value


def normalize_name(name: str) -> str:
    if not isinstance(name, str):
        raise ConfigError("Name is required")
    cleaned = " ".join(name.split())
    if not cleaned:
        raise ConfigError("Name is required")
    if len(cleaned) > 80:
        raise ConfigError("Name must be 80 characters or fewer")
    if any(ord(ch) < 32 for ch in cleaned):
        raise ConfigError("Name contains invalid characters")
    return cleaned


def normalize_local_path(path: str) -> str:
    if not isinstance(path, str) or not path.strip():
        raise ConfigError("Choose a local folder")
    expanded = os.path.expanduser(path.strip())
    if not os.path.isabs(expanded):
        raise ConfigError("Local folder must be an absolute path")
    return os.path.normpath(expanded)


def normalize_remote_subpath(path: str) -> str:
    """Return a relative remote folder path with no leading slash."""

    if not isinstance(path, str):
        raise ConfigError("Remote folder path is invalid")
    cleaned = path.strip().replace("\\", "/").strip("/")
    if cleaned == "":
        return ""
    if "\x00" in cleaned:
        raise ConfigError("Remote folder path is invalid")
    parts = cleaned.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ConfigError("Remote folder path cannot contain empty, '.' or '..' segments")
    return "/".join(parts)


def normalize_drive_type(value: str) -> str:
    if not isinstance(value, str):
        raise ConfigError("Drive type must be personal, business, or documentLibrary")
    key = value.strip().lower().replace(" ", "").replace("-", "")
    if key not in _DRIVE_ALIASES:
        raise ConfigError("Drive type must be personal, business, or documentLibrary")
    return _DRIVE_ALIASES[key]


def normalize_drive_id(value: str) -> str:
    if not isinstance(value, str):
        raise ConfigError("A drive ID is required for Microsoft accounts")
    cleaned = value.strip()
    if not cleaned:
        raise ConfigError("A drive ID is required for Microsoft accounts")
    if any(ch.isspace() for ch in cleaned):
        raise ConfigError("Drive ID cannot contain spaces")
    if len(cleaned) > 512:
        raise ConfigError("Drive ID is too long")
    return cleaned


def normalize_tenant_url(url: str) -> str:
    if not isinstance(url, str):
        raise ConfigError("Tenant URL must start with https://")
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return ""
    if not cleaned.startswith("https://") or " " in cleaned:
        raise ConfigError("Tenant URL must start with https://")
    return cleaned


def normalize_interval(minutes: int) -> int:
    if isinstance(minutes, bool) or not isinstance(minutes, int):
        raise ConfigError("Interval must be a whole number of minutes")
    if minutes < 1 or minutes > 24 * 60:
        raise ConfigError("Interval must be between 1 and 1440 minutes")
    return minutes


def normalize_poll_seconds(seconds: int) -> int:
    if isinstance(seconds, bool) or not isinstance(seconds, int):
        raise ConfigError("Remote poll must be a whole number of seconds")
    if seconds < 15 or seconds > 3600:
        raise ConfigError("Remote poll must be between 15 and 3600 seconds")
    return seconds


def normalize_debounce_seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError("Local debounce must be a number of seconds")
    seconds = float(value)
    if seconds < 2 or seconds > 5:
        raise ConfigError("Local debounce must be between 2 and 5 seconds")
    return seconds


def normalize_theme(value: str) -> str:
    if not isinstance(value, str):
        raise ConfigError("Theme must be system, light, or dark")
    key = value.strip().lower()
    if key not in {"system", "light", "dark"}:
        raise ConfigError("Theme must be system, light, or dark")
    return key


def _as_bool(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{label} must be true or false")
    return value


def make_remote_name(provider: str, account_id: str) -> str:
    if provider not in {"drive", "onedrive"}:
        raise ConfigError("Unknown provider")
    suffix = "".join(ch for ch in account_id.lower() if ch in "0123456789abcdef")[:8]
    if len(suffix) < 8:
        raise ConfigError("Invalid id")
    prefix = "gdrive" if provider == "drive" else "onedrive"
    return f"forgesync_{prefix}_{suffix}"


@dataclass
class Settings:
    sync_interval_minutes: int = 15
    launch_at_login: bool = False
    start_minimized: bool = False
    paused: bool = False
    rclone_path: str = ""
    max_log_entries: int = 1000
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    bwlimit: str = ""
    instant_sync: bool = True
    remote_poll_seconds: int = 60
    local_debounce_seconds: float = 3.0
    theme: str = "system"

    def to_dict(self) -> dict:
        return {
            "sync_interval_minutes": self.sync_interval_minutes,
            "launch_at_login": self.launch_at_login,
            "start_minimized": self.start_minimized,
            "paused": self.paused,
            "rclone_path": self.rclone_path,
            "max_log_entries": self.max_log_entries,
            "google_client_id": self.google_client_id,
            "google_client_secret": self.google_client_secret,
            "microsoft_client_id": self.microsoft_client_id,
            "microsoft_client_secret": self.microsoft_client_secret,
            "bwlimit": self.bwlimit,
            "instant_sync": self.instant_sync,
            "remote_poll_seconds": self.remote_poll_seconds,
            "local_debounce_seconds": self.local_debounce_seconds,
            "theme": self.theme,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Settings:
        if not isinstance(data, dict):
            raise ConfigError("Settings must be an object")
        settings = cls()
        if "sync_interval_minutes" in data:
            settings.sync_interval_minutes = normalize_interval(data["sync_interval_minutes"])
        for key in ("launch_at_login", "start_minimized", "paused", "instant_sync"):
            if key in data:
                setattr(settings, key, _as_bool(data[key], key))
        for key in (
            "rclone_path",
            "google_client_id",
            "google_client_secret",
            "microsoft_client_id",
            "microsoft_client_secret",
            "bwlimit",
        ):
            if key in data:
                if not isinstance(data[key], str):
                    raise ConfigError(f"{key} must be a string")
                setattr(settings, key, data[key].strip())
        if "max_log_entries" in data:
            value = data["max_log_entries"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 50 or value > 100000:
                raise ConfigError("max_log_entries is out of range")
            settings.max_log_entries = value
        if "remote_poll_seconds" in data:
            settings.remote_poll_seconds = normalize_poll_seconds(data["remote_poll_seconds"])
        if "local_debounce_seconds" in data:
            settings.local_debounce_seconds = normalize_debounce_seconds(data["local_debounce_seconds"])
        if "theme" in data:
            settings.theme = normalize_theme(data["theme"])
        return settings


@dataclass
class MicrosoftIdentity:
    id: str
    label: str
    anchor_remote: str
    client_id: str = ""
    client_secret: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "anchor_remote": self.anchor_remote,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }

    @classmethod
    def from_dict(cls, data: dict) -> MicrosoftIdentity:
        if not isinstance(data, dict):
            raise ConfigError("Identity must be an object")
        return cls(
            id=assert_id(data.get("id", "")),
            label=normalize_name(str(data.get("label", ""))),
            anchor_remote=_remote_name(data.get("anchor_remote", "")),
            client_id=_optional_str(data.get("client_id", ""), "client_id"),
            client_secret=_optional_str(data.get("client_secret", ""), "client_secret"),
        )


@dataclass
class SyncAccount:
    id: str
    name: str
    provider: str
    remote: str
    local_path: str
    selected_paths: list[str] = field(default_factory=list)
    sync_entire_drive: bool = True
    drive_type: str = ""
    drive_id: str = ""
    site_id: str = ""
    site_name: str = ""
    site_url: str = ""
    library_name: str = ""
    tenant_url: str = ""
    identity_id: str = ""
    paused: bool = False
    enabled: bool = True
    armed: bool = False
    bootstrapped: bool = False
    needs_resync: bool = False
    filters_hash: str = ""
    last_sync_at: str | None = None
    last_status: str = "never"
    last_message: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "remote": self.remote,
            "local_path": self.local_path,
            "selected_paths": list(self.selected_paths),
            "sync_entire_drive": self.sync_entire_drive,
            "drive_type": self.drive_type,
            "drive_id": self.drive_id,
            "site_id": self.site_id,
            "site_name": self.site_name,
            "site_url": self.site_url,
            "library_name": self.library_name,
            "tenant_url": self.tenant_url,
            "identity_id": self.identity_id,
            "paused": self.paused,
            "enabled": self.enabled,
            "armed": self.armed,
            "bootstrapped": self.bootstrapped,
            "needs_resync": self.needs_resync,
            "filters_hash": self.filters_hash,
            "last_sync_at": self.last_sync_at,
            "last_status": self.last_status,
            "last_message": self.last_message,
        }

    @classmethod
    def from_dict(cls, data: dict) -> SyncAccount:
        if not isinstance(data, dict):
            raise ConfigError("Account must be an object")
        provider = data.get("provider")
        if provider not in {"drive", "onedrive"}:
            raise ConfigError("Provider must be drive or onedrive")
        paths = data.get("selected_paths", [])
        if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
            raise ConfigError("selected_paths must be a list of strings")
        drive_type = data.get("drive_type", "")
        if provider == "onedrive":
            drive_type = normalize_drive_type(drive_type)
            drive_id = normalize_drive_id(data.get("drive_id", ""))
        else:
            if drive_type not in ("", None):
                raise ConfigError("Google Drive accounts do not use a Microsoft drive type")
            drive_type = ""
            drive_id = ""
            if data.get("drive_id"):
                raise ConfigError("Google Drive accounts do not use a Microsoft drive id")
        identity_id = data.get("identity_id", "") or ""
        if identity_id:
            identity_id = assert_id(identity_id)
        if provider == "onedrive" and not identity_id:
            raise ConfigError("Microsoft accounts need a sign-in identity")
        if provider == "drive" and identity_id:
            raise ConfigError("Google Drive accounts do not use a Microsoft sign-in")
        last_sync = data.get("last_sync_at")
        if last_sync is not None and not isinstance(last_sync, str):
            raise ConfigError("last_sync_at must be a string or null")
        account = cls(
            id=assert_id(data.get("id", "")),
            name=normalize_name(str(data.get("name", ""))),
            provider=provider,
            remote=_remote_name(data.get("remote", "")),
            local_path=normalize_local_path(str(data.get("local_path", ""))),
            selected_paths=[normalize_remote_subpath(item) for item in paths if item.strip()],
            sync_entire_drive=_as_bool(data.get("sync_entire_drive", True), "sync_entire_drive"),
            drive_type=drive_type,
            drive_id=drive_id,
            site_id=_optional_str(data.get("site_id", ""), "site_id"),
            site_name=_optional_str(data.get("site_name", ""), "site_name"),
            site_url=_optional_str(data.get("site_url", ""), "site_url"),
            library_name=_optional_str(data.get("library_name", ""), "library_name"),
            tenant_url=normalize_tenant_url(data.get("tenant_url", "") or ""),
            identity_id=identity_id,
            paused=_as_bool(data.get("paused", False), "paused"),
            enabled=_as_bool(data.get("enabled", True), "enabled"),
            armed=_as_bool(data.get("armed", False), "armed"),
            bootstrapped=_as_bool(data.get("bootstrapped", False), "bootstrapped"),
            needs_resync=_as_bool(data.get("needs_resync", False), "needs_resync"),
            filters_hash=_optional_str(data.get("filters_hash", ""), "filters_hash"),
            last_sync_at=last_sync,
            last_status=_optional_str(data.get("last_status", "never"), "last_status") or "never",
            last_message=_optional_str(data.get("last_message", ""), "last_message"),
        )
        if account.sync_entire_drive:
            account.selected_paths = []
        return account


@dataclass
class Conflict:
    id: str
    account_id: str
    account_name: str
    subject: str
    message: str
    time: str
    acknowledged: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "account_id": self.account_id,
            "account_name": self.account_name,
            "subject": self.subject,
            "message": self.message,
            "time": self.time,
            "acknowledged": self.acknowledged,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Conflict:
        if not isinstance(data, dict):
            raise ConfigError("Conflict must be an object")
        return cls(
            id=assert_id(data.get("id", "")),
            account_id=assert_id(data.get("account_id", "")),
            account_name=_optional_str(data.get("account_name", ""), "account_name"),
            subject=_optional_str(data.get("subject", ""), "subject") or "(unknown file)",
            message=_optional_str(data.get("message", ""), "message"),
            time=_optional_str(data.get("time", ""), "time"),
            acknowledged=_as_bool(data.get("acknowledged", False), "acknowledged"),
        )


def _optional_str(value: object, label: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ConfigError(f"{label} must be a string")
    return value


def _remote_name(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", value):
        raise ConfigError("rclone remote name is invalid")
    return value
