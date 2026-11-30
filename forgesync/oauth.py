from __future__ import annotations

import json
import re

_PASTE_RE = re.compile(
    r"Paste the following into your remote machine\s*-+>\s*(.*?)\s*<---\s*End paste",
    re.DOTALL,
)
_AUTH_URL_RE = re.compile(r"https?://(?:127\.0\.0\.1|localhost):\d+/auth\S*", re.IGNORECASE)


class TokenError(Exception):
    """rclone did not produce a usable OAuth token."""


def extract_auth_url(output: str) -> str | None:
    match = _AUTH_URL_RE.search(output)
    if not match:
        return None
    return match.group(0).rstrip(").,")


def parse_token_blob(text: str) -> str:
    """Return a compact JSON token from rclone authorize output or a pasted blob."""

    if not isinstance(text, str) or not text.strip():
        raise TokenError("Paste the token rclone printed after sign-in")
    match = _PASTE_RE.search(text)
    candidate = match.group(1).strip() if match else text.strip()
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start < 0 or end <= start:
        raise TokenError("The token must be the JSON block rclone prints")
    try:
        data = json.loads(candidate[start : end + 1])
    except json.JSONDecodeError as exc:
        raise TokenError("The token text is not valid JSON") from exc
    if not isinstance(data, dict):
        raise TokenError("The token text is not a JSON object")
    if "access_token" not in data and "refresh_token" not in data:
        raise TokenError("The token is missing access_token and refresh_token")
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


def access_token_from_blob(blob: str) -> str:
    try:
        data = json.loads(blob)
    except json.JSONDecodeError as exc:
        raise TokenError("The token text is not valid JSON") from exc
    token = data.get("access_token")
    if not isinstance(token, str) or not token:
        raise TokenError("The token has no access_token yet")
    return token


def token_from_config_dump(data: dict, remote: str) -> str:
    if not isinstance(data, dict) or remote not in data or not isinstance(data[remote], dict):
        raise TokenError(f"rclone has no remote named {remote}")
    token = data[remote].get("token")
    if isinstance(token, dict):
        return parse_token_blob(json.dumps(token))
    if isinstance(token, str):
        return parse_token_blob(token)
    raise TokenError(f"Remote {remote} has no OAuth token")
