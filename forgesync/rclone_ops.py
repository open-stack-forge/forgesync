"""Create rclone remotes via librclone, the rclone CLI, or a direct config write."""

from __future__ import annotations

import json
import subprocess
from typing import Any

from forgesync.applog import log_line
from forgesync.rclone_cmd import (
    build_config_delete,
    build_config_dump,
    build_drive_config_create,
    build_lsf_command,
    build_onedrive_config_create,
    find_rclone,
    parse_lsf_dirs,
)
from forgesync.rclone_configfile import delete_remote as delete_ini
from forgesync.rclone_configfile import dump_remotes as dump_ini
from forgesync.rclone_configfile import write_remote
from forgesync.rclone_lib import RcloneRPCError, RcloneUnavailable, available, rpc


def create_drive_remote(
    name: str,
    token: str,
    *,
    client_id: str = "",
    client_secret: str = "",
    rclone_bin: str | None = None,
) -> str:
    parameters: dict[str, str] = {
        "token": token,
        "scope": "drive",
        "config_is_local": "false",
    }
    if client_id:
        parameters["client_id"] = client_id
        parameters["client_secret"] = client_secret
    return create_remote("drive", name, parameters, rclone_bin=rclone_bin)


def create_onedrive_remote(
    name: str,
    token: str,
    *,
    drive_id: str,
    drive_type: str,
    client_id: str = "",
    client_secret: str = "",
    tenant_url: str = "",
    rclone_bin: str | None = None,
) -> str:
    parameters: dict[str, str] = {
        "token": token,
        "drive_id": drive_id,
        "drive_type": drive_type,
        "config_is_local": "false",
    }
    if client_id:
        parameters["client_id"] = client_id
        parameters["client_secret"] = client_secret
    if tenant_url:
        parameters["tenant_url"] = tenant_url
    return create_remote("onedrive", name, parameters, rclone_bin=rclone_bin)


def create_remote(
    kind: str,
    name: str,
    parameters: dict[str, str],
    *,
    rclone_bin: str | None = None,
) -> str:
    if available():
        try:
            rpc(
                "config/create",
                {
                    "name": name,
                    "type": kind,
                    "parameters": parameters,
                    "opt": {"nonInteractive": True},
                },
            )
            log_line(f"config create {name} via librclone")
            return "librclone"
        except (RcloneRPCError, RcloneUnavailable, OSError) as exc:
            log_line(f"librclone config/create failed: {exc}")
    binary = rclone_bin or find_rclone()
    if binary:
        if kind == "drive":
            command = build_drive_config_create(
                binary,
                name,
                parameters["token"],
                client_id=parameters.get("client_id", ""),
                client_secret=parameters.get("client_secret", ""),
            )
        else:
            command = build_onedrive_config_create(
                binary,
                name,
                parameters["token"],
                drive_id=parameters.get("drive_id", ""),
                drive_type=parameters.get("drive_type", "personal"),
                client_id=parameters.get("client_id", ""),
                client_secret=parameters.get("client_secret", ""),
                tenant_url=parameters.get("tenant_url", ""),
            )
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"Could not save {name}")
        log_line(f"config create {name} via rclone CLI")
        return "cli"
    write_remote(name, {"type": kind, **parameters})
    log_line(f"config create {name} via rclone.conf")
    return "ini"


def delete_remote_name(name: str, *, rclone_bin: str | None = None) -> None:
    if available():
        try:
            rpc("config/delete", {"name": name})
            return
        except (RcloneRPCError, RcloneUnavailable, OSError) as exc:
            log_line(f"librclone config/delete failed: {exc}")
    binary = rclone_bin or find_rclone()
    if binary:
        subprocess.run(build_config_delete(binary, name), check=False, capture_output=True, text=True)
        return
    delete_ini(name)


def dump_config(*, rclone_bin: str | None = None) -> dict[str, Any]:
    if available():
        try:
            return rpc("config/dump", {})
        except (RcloneRPCError, RcloneUnavailable, OSError) as exc:
            log_line(f"librclone config/dump failed: {exc}")
    binary = rclone_bin or find_rclone()
    if binary:
        result = subprocess.run(build_config_dump(binary), check=False, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "Could not read rclone's saved token.")
        return json.loads(result.stdout or "{}")
    return dump_ini()


def list_remote_dirs(remote: str, subpath: str = "", *, rclone_bin: str | None = None) -> list[str]:
    if available():
        try:
            from forgesync.rclone_cmd import remote_spec

            listed = rpc(
                "operations/list",
                {
                    "fs": remote_spec(remote, subpath),
                    "dirsOnly": True,
                    "recurse": False,
                },
            )
            names: list[str] = []
            for item in listed.get("list") or []:
                name = str(item.get("Name") or item.get("Path") or "").strip().strip("/")
                if name and name not in names:
                    names.append(name)
            return names
        except (RcloneRPCError, RcloneUnavailable, OSError) as exc:
            log_line(f"librclone operations/list failed: {exc}")
    binary = rclone_bin or find_rclone()
    if not binary:
        return []
    result = subprocess.run(build_lsf_command(binary, remote, subpath), check=False, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not list remote folders")
    return parse_lsf_dirs(result.stdout)


def core_version() -> str:
    data = rpc("core/version", {})
    version = data.get("version") or data.get("decomposed") or data
    return str(version)
