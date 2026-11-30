from __future__ import annotations

import base64
import json
import os
import re
import shutil
from pathlib import Path

from forgesync.models import ConfigError, normalize_drive_id, normalize_drive_type, normalize_tenant_url

MIN_RCLONE = (1, 66, 0)
_VERSION_RE = re.compile(r"rclone v(\d+)\.(\d+)\.(\d+)")
_SECRET_KEYS = {"token", "client_secret", "config_token"}
# Flatpak installs the static binary on PATH as /app/bin/rclone. Packages use /opt.
BUNDLED_CANDIDATES = ("/app/bin/rclone", "/opt/forgesync/bin/rclone")


def _executable(path: Path) -> str | None:
    if path.is_file() and os.access(path, os.X_OK):
        return str(path)
    return None


def find_rclone(explicit: str = "") -> str | None:
    """Prefer an explicit path, then a bundled binary, then rclone on PATH."""

    if explicit:
        return _executable(Path(explicit).expanduser())
    for candidate in BUNDLED_CANDIDATES:
        found = _executable(Path(candidate))
        if found:
            return found
    found = shutil.which("rclone")
    return found or None


def parse_rclone_version(text: str) -> tuple[int, int, int] | None:
    match = _VERSION_RE.search(text)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def version_is_supported(version: tuple[int, int, int] | None) -> bool:
    return version is not None and version >= MIN_RCLONE


def remote_spec(remote: str, subpath: str = "") -> str:
    if subpath:
        return f"{remote}:{subpath}"
    return f"{remote}:"


def _authorize_blob(provider: str, client_id: str, client_secret: str) -> str:
    payload: dict[str, str] = {"client_id": client_id, "client_secret": client_secret}
    if provider == "drive":
        payload["scope"] = "drive"
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


def build_authorize_command(
    rclone: str,
    provider: str,
    *,
    client_id: str = "",
    client_secret: str = "",
    no_browser: bool = True,
) -> list[str]:
    if provider not in {"drive", "onedrive"}:
        raise ConfigError("Authorize provider must be drive or onedrive")
    command = [rclone, "authorize", provider]
    if client_id:
        command.append(_authorize_blob(provider, client_id, client_secret))
    if no_browser:
        command.append("--auth-no-open-browser")
    return command


def build_drive_config_create(
    rclone: str,
    remote: str,
    token: str,
    *,
    client_id: str = "",
    client_secret: str = "",
) -> list[str]:
    command = [
        rclone,
        "config",
        "create",
        remote,
        "drive",
        "token",
        token,
        "scope",
        "drive",
        "config_is_local",
        "false",
        "--non-interactive",
    ]
    if client_id:
        command.extend(["client_id", client_id, "client_secret", client_secret])
    return command


def build_onedrive_config_create(
    rclone: str,
    remote: str,
    token: str,
    *,
    drive_id: str,
    drive_type: str,
    client_id: str = "",
    client_secret: str = "",
    tenant_url: str = "",
) -> list[str]:
    """Create an rclone onedrive remote for personal, business, or SharePoint."""

    normalized_type = normalize_drive_type(drive_type)
    normalized_id = normalize_drive_id(drive_id)
    normalized_tenant = normalize_tenant_url(tenant_url)
    command = [
        rclone,
        "config",
        "create",
        remote,
        "onedrive",
        "token",
        token,
        "drive_id",
        normalized_id,
        "drive_type",
        normalized_type,
        "config_is_local",
        "false",
        "--non-interactive",
    ]
    if client_id:
        command.extend(["client_id", client_id, "client_secret", client_secret])
    if normalized_tenant:
        command.extend(["tenant_url", normalized_tenant])
    return command


def build_config_delete(rclone: str, remote: str) -> list[str]:
    return [rclone, "config", "delete", remote]


def build_config_dump(rclone: str) -> list[str]:
    return [rclone, "config", "dump"]


def build_version_command(rclone: str) -> list[str]:
    return [rclone, "version"]


def build_lsf_command(rclone: str, remote: str, subpath: str = "") -> list[str]:
    return [rclone, "lsf", remote_spec(remote, subpath), "--dirs-only", "--max-depth", "1"]


def build_bisync_command(
    rclone: str,
    local_path: str,
    remote: str,
    *,
    provider: str,
    resync: bool,
    workdir: str,
    filters_file: str | None = None,
    bwlimit: str = "",
    conflict_suffix_local: str = "forgesync-local",
    conflict_suffix_cloud: str = "forgesync-cloud",
    backup_dir1: str = "",
    backup_dir2: str = "",
) -> list[str]:
    command = [
        rclone,
        "bisync",
        local_path,
        remote_spec(remote),
        "--workdir",
        workdir,
        "--create-empty-src-dirs",
        "--resilient",
        "--recover",
        "--use-json-log",
        "-v",
        "--stats",
        "30s",
        "--stats-log-level",
        "NOTICE",
    ]
    if provider == "drive":
        command.append("--drive-skip-gdocs")
    if resync:
        command.extend(["--resync-mode", "newer"])
    else:
        command.extend(
            [
                "--conflict-resolve",
                "none",
                "--conflict-loser",
                "pathname",
                "--conflict-suffix",
                f"{conflict_suffix_local},{conflict_suffix_cloud}",
            ]
        )
    if filters_file:
        command.extend(["--filters-file", filters_file])
    if bwlimit:
        command.extend(["--bwlimit", bwlimit])
    if backup_dir1:
        command.extend(["--backup-dir1", backup_dir1])
    if backup_dir2:
        command.extend(["--backup-dir2", backup_dir2])
    return command


def redact_argv(argv: list[str]) -> list[str]:
    redacted: list[str] = []
    mask_next = False
    for part in argv:
        if mask_next:
            redacted.append("***")
            mask_next = False
            continue
        redacted.append(part)
        if part in _SECRET_KEYS:
            mask_next = True
    return redacted


def parse_lsf_dirs(text: str) -> list[str]:
    names: list[str] = []
    for line in text.splitlines():
        name = line.strip().strip("/")
        if not name or name in {".", ".."}:
            continue
        if "/" in name:
            name = name.split("/", 1)[0]
        if name not in names:
            names.append(name)
    return names
