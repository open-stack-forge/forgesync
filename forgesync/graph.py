from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass

from forgesync.models import ConfigError, normalize_drive_id, normalize_drive_type

MY_DRIVES_PATH = "/me/drives"
MY_DRIVE_PATH = "/me/drive"
ME_PATH = "/me"

_SHAREPOINT_URL_RE = re.compile(r"https://[^/\s]+\.sharepoint\.com(/[^?\s#]*)", re.IGNORECASE)

ADMIN_CONSENT_NOTE = (
    "A work or school tenant may require an administrator to approve this application "
    "before OneDrive for Business or SharePoint can be used. Searching SharePoint sites "
    "needs the Microsoft Graph permission Sites.Read.All, and many tenants grant that "
    "only after admin consent. If consent has not been granted, sign-in or site search "
    "fails with an authorization error. You can still add a library by pasting its drive ID "
    "when you already have access, or register an application in your own tenant and set "
    "its client ID in Preferences."
)


class GraphLookupError(Exception):
    """A Microsoft Graph listing returned nothing usable."""


class GraphError(Exception):
    def __init__(self, status: int, body: str) -> None:
        self.status = status
        self.body = body
        super().__init__(explain_graph_error(status, body))


@dataclass(frozen=True)
class DriveInfo:
    drive_id: str
    name: str
    drive_type: str
    web_url: str = ""


@dataclass(frozen=True)
class SiteInfo:
    site_id: str
    name: str
    web_url: str = ""


@dataclass(frozen=True)
class LibrarySelection:
    drive_id: str
    drive_type: str
    library_name: str
    site_id: str = ""
    site_name: str = ""
    site_url: str = ""
    tenant_url: str = ""


def sharepoint_relative_path(text: str) -> str:
    """Match rclone's site URL handling.

    A full SharePoint URL contributes its server-relative path. A bare site name
    is looked up under ``/sites/<name>``.
    """

    raw = text.strip()
    if not raw:
        raise GraphLookupError("Enter a SharePoint site name or URL")
    match = _SHAREPOINT_URL_RE.search(raw)
    if match:
        relative = match.group(1).rstrip("/") or "/"
        if not relative.startswith("/"):
            relative = "/" + relative
        return relative
    name = raw.strip("/")
    if name.startswith("sites/") or name.startswith("teams/"):
        return "/" + name
    return "/sites/" + name


def site_lookup_path(text: str) -> str:
    relative = sharepoint_relative_path(text)
    encoded = "/".join(urllib.parse.quote(part) for part in relative.split("/"))
    return "/sites/root:" + encoded


def search_sites_path(term: str) -> str:
    cleaned = term.strip()
    if not cleaned:
        raise GraphLookupError("Enter a site name to search for")
    return "/sites?search=" + urllib.parse.quote(cleaned)


def site_drives_path(site_id: str) -> str:
    cleaned = site_id.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise GraphLookupError("Site id is missing")
    return "/sites/" + urllib.parse.quote(cleaned, safe=",") + "/drives"


def drive_root_path(drive_id: str) -> str:
    cleaned = normalize_drive_id(drive_id)
    return "/drives/" + urllib.parse.quote(cleaned, safe="!-_.") + "/root"


def graph_error_message(body: str) -> str:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body.strip()
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        message = error.get("message") or error.get("code") or ""
        code = error.get("code") or ""
        if message and code and code not in message:
            return f"{code}: {message}"
        return str(message or code or body).strip()
    return body.strip()


def explain_graph_error(status: int, body: str) -> str:
    message = graph_error_message(body)
    low = f"{status} {message}".lower()
    needs_consent = status in {401, 403} or any(
        token in low
        for token in ("consent", "authorization_requestdenied", "accessdenied", "access denied", "forbidden")
    )
    if needs_consent:
        detail = message or f"Microsoft Graph returned HTTP {status}"
        return ADMIN_CONSENT_NOTE + "\n\n" + detail
    return message or f"Microsoft Graph returned HTTP {status}"


def identity_label_from_profile(payload: dict) -> str:
    if not isinstance(payload, dict):
        return "Microsoft account"
    for key in ("mail", "userPrincipalName", "displayName"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "Microsoft account"


def parse_drive_resource(payload: dict) -> DriveInfo:
    if not isinstance(payload, dict):
        raise GraphLookupError("Drive listing was not an object")
    drive_id = str(payload.get("id") or "").strip()
    if not drive_id:
        raise GraphLookupError("Drive listing was missing an id")
    name = str(payload.get("name") or "Drive").strip() or "Drive"
    raw_type = str(payload.get("driveType") or "")
    drive_type = ""
    if raw_type:
        try:
            drive_type = normalize_drive_type(raw_type)
        except ConfigError:
            drive_type = ""
    web_url = str(payload.get("webUrl") or "")
    return DriveInfo(drive_id=drive_id, name=name, drive_type=drive_type, web_url=web_url)


def parse_drives_payload(payload: dict) -> list[DriveInfo]:
    if not isinstance(payload, dict):
        raise GraphLookupError("Drive listing was not an object")
    values = payload.get("value") or []
    if not isinstance(values, list):
        raise GraphLookupError("Drive listing was missing a value array")
    drives: list[DriveInfo] = []
    for item in values:
        if isinstance(item, dict):
            drives.append(parse_drive_resource(item))
    return drives


def merge_drive(drives: list[DriveInfo], extra: DriveInfo | None) -> list[DriveInfo]:
    """Append ``/me/drive`` when ``/me/drives`` omitted it, matching rclone."""

    if extra is None:
        return list(drives)
    if any(item.drive_id == extra.drive_id for item in drives):
        return list(drives)
    return [*drives, extra]


def parse_sites_payload(payload: dict) -> list[SiteInfo]:
    if not isinstance(payload, dict):
        raise GraphLookupError("Site search was not an object")
    values = payload.get("value") or []
    if not isinstance(values, list):
        raise GraphLookupError("Site search was missing a value array")
    sites: list[SiteInfo] = []
    for item in values:
        if isinstance(item, dict):
            sites.append(parse_site_resource(item))
    return sites


def parse_site_resource(payload: dict) -> SiteInfo:
    if not isinstance(payload, dict):
        raise GraphLookupError("Site response was not an object")
    site_id = str(payload.get("id") or "").strip()
    if not site_id:
        raise GraphLookupError("Site response did not include an id")
    name = payload.get("displayName") or payload.get("name") or site_id
    if not isinstance(name, str) or not name.strip():
        name = site_id
    return SiteInfo(site_id=site_id, name=name.strip(), web_url=str(payload.get("webUrl") or ""))


def drive_type_from_root(payload: dict) -> str:
    if not isinstance(payload, dict):
        raise GraphLookupError("Drive root response was not an object")
    reference = payload.get("parentReference") or {}
    raw = ""
    if isinstance(reference, dict):
        raw = str(reference.get("driveType") or "")
    if not raw:
        raw = str(payload.get("driveType") or "")
    if not raw:
        raise GraphLookupError("Drive root did not include a drive type")
    return normalize_drive_type(raw)


def root_library_name(payload: dict, fallback: str = "Document library") -> str:
    name = str(payload.get("name") or "").strip() if isinstance(payload, dict) else ""
    if not name or name.lower() == "root":
        return fallback
    return name


class GraphClient:
    """Minimal client surface used by the lookup helpers."""

    def get_json(self, path: str) -> dict:
        raise NotImplementedError


def collect_my_drives(client: GraphClient) -> list[DriveInfo]:
    first_error: Exception | None = None
    drives: list[DriveInfo] = []
    try:
        drives = parse_drives_payload(client.get_json(MY_DRIVES_PATH))
    except (GraphError, GraphLookupError) as exc:
        first_error = exc
    try:
        extra = parse_drive_resource(client.get_json(MY_DRIVE_PATH))
        drives = merge_drive(drives, extra)
    except (GraphError, GraphLookupError) as exc:
        if not drives:
            raise first_error or exc
    if not drives:
        raise GraphLookupError("No OneDrive drives were returned for this account")
    return drives


def collect_sites(client: GraphClient, term: str) -> list[SiteInfo]:
    sites = parse_sites_payload(client.get_json(search_sites_path(term)))
    if not sites:
        raise GraphLookupError(f"No SharePoint sites matched {term!r}")
    return sites


def collect_site_by_input(client: GraphClient, text: str) -> SiteInfo:
    return parse_site_resource(client.get_json(site_lookup_path(text)))


def collect_libraries(client: GraphClient, site_id: str) -> list[DriveInfo]:
    drives = parse_drives_payload(client.get_json(site_drives_path(site_id)))
    if not drives:
        raise GraphLookupError("That site did not return any document libraries")
    return drives


def collect_drive_root(client: GraphClient, drive_id: str) -> DriveInfo:
    payload = client.get_json(drive_root_path(drive_id))
    drive_type = drive_type_from_root(payload)
    web_url = str(payload.get("webUrl") or "") if isinstance(payload, dict) else ""
    return DriveInfo(
        drive_id=normalize_drive_id(drive_id),
        name=root_library_name(payload),
        drive_type=drive_type,
        web_url=web_url,
    )
