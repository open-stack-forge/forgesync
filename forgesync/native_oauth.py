"""Native OAuth for Google Drive and Microsoft, using rclone's public clients.

ForgeSync talks to the identity provider itself. It does not run ``rclone authorize``.
The browser is opened on the real HTTPS authorization URL. A loopback HTTP server
on ``127.0.0.1:53682`` (the redirect URI registered for rclone's client IDs)
receives the code. PKCE is used when the provider accepts it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from forgesync.applog import log_line
from forgesync.authproc import AUTH_HOST, AUTH_PORT

# rclone v1.76.0 backend/drive/drive.go and backend/onedrive/onedrive.go.
# Secrets are rclone's obscure.MustReveal of the encrypted values in those files.
RCLONE_GOOGLE_CLIENT_ID = "202264815644.apps.googleusercontent.com"
RCLONE_GOOGLE_CLIENT_SECRET = "X4Z3ca8xfWDb1Voo-F9a7ZxJ"
RCLONE_MICROSOFT_CLIENT_ID = "b15665d9-eda6-4092-8539-0eec376afd59"
RCLONE_MICROSOFT_CLIENT_SECRET = "qtyfaBBYA403=unZUP40~_#"

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPE = "https://www.googleapis.com/auth/drive"

MICROSOFT_AUTH_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
MICROSOFT_TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
MICROSOFT_SCOPE = (
    "Files.Read Files.ReadWrite Files.Read.All Files.ReadWrite.All "
    "Sites.Read.All offline_access User.Read"
)

DEFAULT_REDIRECT_PORT = AUTH_PORT
SUCCESS_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>ForgeSync</title></head>
<body style="font-family:sans-serif;padding:2rem;">
<h1>Signed in</h1>
<p>You can close this tab and return to ForgeSync.</p>
</body></html>
"""
FAILURE_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>ForgeSync</title></head>
<body style="font-family:sans-serif;padding:2rem;">
<h1>Sign-in did not finish</h1>
<p>{message}</p>
</body></html>
"""


class OAuthError(Exception):
    """The native OAuth loopback or token exchange failed."""


def default_client(provider: str) -> tuple[str, str]:
    if provider == "drive":
        return RCLONE_GOOGLE_CLIENT_ID, RCLONE_GOOGLE_CLIENT_SECRET
    if provider == "onedrive":
        return RCLONE_MICROSOFT_CLIENT_ID, RCLONE_MICROSOFT_CLIENT_SECRET
    raise OAuthError(f"Unsupported provider {provider}")


def make_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def redirect_uri(host: str = AUTH_HOST, port: int = DEFAULT_REDIRECT_PORT) -> str:
    return f"http://{host}:{port}/"


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _token_expiry(expires_in: int | None) -> str:
    seconds = int(expires_in) if expires_in else 3600
    expiry = datetime.now(timezone.utc) + timedelta(seconds=max(seconds, 60))
    return expiry.isoformat().replace("+00:00", "Z")


def rclone_token_json(payload: dict) -> str:
    """Shape a token endpoint response the way rclone stores it."""

    if not isinstance(payload, dict):
        raise OAuthError("Token endpoint did not return a JSON object")
    if payload.get("error"):
        detail = payload.get("error_description") or payload["error"]
        raise OAuthError(str(detail))
    access = payload.get("access_token")
    refresh = payload.get("refresh_token")
    if not access and not refresh:
        raise OAuthError("Token endpoint returned no access_token or refresh_token")
    data = {
        "access_token": access or "",
        "token_type": payload.get("token_type") or "Bearer",
        "refresh_token": refresh or "",
        "expiry": _token_expiry(payload.get("expires_in")),
    }
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


def authorization_params(
    provider: str,
    *,
    client_id: str,
    redirect: str,
    state: str,
    challenge: str | None,
) -> dict[str, str]:
    if provider == "drive":
        params = {
            "client_id": client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": GOOGLE_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    elif provider == "onedrive":
        params = {
            "client_id": client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "response_mode": "query",
            "scope": MICROSOFT_SCOPE,
            "state": state,
        }
    else:
        raise OAuthError(f"Unsupported provider {provider}")
    if challenge:
        params["code_challenge"] = challenge
        params["code_challenge_method"] = "S256"
    return params


def build_authorization_url(provider: str, params: dict[str, str], *, auth_url: str | None = None) -> str:
    if auth_url:
        base = auth_url
    elif provider == "drive":
        base = GOOGLE_AUTH_URL
    elif provider == "onedrive":
        base = MICROSOFT_AUTH_URL
    else:
        raise OAuthError(f"Unsupported provider {provider}")
    return base + "?" + urllib.parse.urlencode(params)


def token_endpoint(provider: str, override: str | None = None) -> str:
    if override:
        return override
    if provider == "drive":
        return GOOGLE_TOKEN_URL
    if provider == "onedrive":
        return MICROSOFT_TOKEN_URL
    raise OAuthError(f"Unsupported provider {provider}")


def exchange_code(
    provider: str,
    *,
    code: str,
    redirect: str,
    client_id: str,
    client_secret: str,
    verifier: str | None,
    token_url: str | None = None,
    opener: Callable[..., object] | None = None,
) -> str:
    """POST the authorization code. Retry without PKCE if the provider rejects it."""

    attempts: list[str | None] = [verifier, None] if verifier else [None]
    last_error = "Token exchange failed"
    seen: set[str | None] = set()
    for item in attempts:
        if item in seen:
            continue
        seen.add(item)
        body = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect,
            "client_id": client_id,
            "client_secret": client_secret,
        }
        if item:
            body["code_verifier"] = item
        encoded = urllib.parse.urlencode(body).encode("utf-8")
        request = urllib.request.Request(
            token_endpoint(provider, token_url),
            data=encoded,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        )
        try:
            if opener is not None:
                with opener(request, timeout=30) as response:
                    raw = response.read()
                    status = getattr(response, "status", 200)
            else:
                with urllib.request.urlopen(request, timeout=30) as response:
                    raw = response.read()
                    status = getattr(response, "status", 200)
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            status = exc.code
            payload = _decode_json(raw)
            last_error = str(payload.get("error_description") or payload.get("error") or raw[:500] or exc)
            if item and _pkce_rejected(payload, last_error):
                log_line(f"oauth token PKCE rejected, retrying without it: {last_error}")
                continue
            raise OAuthError(last_error) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OAuthError(f"Could not reach the token endpoint: {exc}") from exc
        payload = _decode_json(raw)
        if status >= 400:
            last_error = str(payload.get("error_description") or payload.get("error") or raw[:500])
            if item and _pkce_rejected(payload, last_error):
                log_line(f"oauth token PKCE rejected, retrying without it: {last_error}")
                continue
            raise OAuthError(last_error)
        return rclone_token_json(payload)
    raise OAuthError(last_error)


def _decode_json(raw: bytes) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"error": raw.decode("utf-8", "replace")[:500]}
    return data if isinstance(data, dict) else {"error": "not an object"}


def _pkce_rejected(payload: dict, message: str) -> bool:
    blob = f"{payload.get('error', '')} {message}".lower()
    return "code_verifier" in blob or "pkce" in blob or payload.get("error") == "invalid_request"


class _RedirectHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        server: _LoopbackServer = self.server  # type: ignore[assignment]
        if query.get("error"):
            message = query.get("error_description", query.get("error", ["error"]))[0]
            server.fail(message)
            self._reply(400, FAILURE_HTML.format(message=urllib.parse.unquote_plus(message)))
            return
        code = (query.get("code") or [""])[0]
        state = (query.get("state") or [""])[0]
        if not code:
            self._reply(200, SUCCESS_HTML.replace("Signed in", "Waiting for sign-in"))
            return
        server.succeed(code, state)
        self._reply(200, SUCCESS_HTML)

    def _reply(self, status: int, html: str) -> None:
        payload = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _LoopbackServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int]) -> None:
        super().__init__(address, _RedirectHandler)
        self._lock = threading.Lock()
        self.code: str | None = None
        self.state: str | None = None
        self.error: str | None = None
        self._done = threading.Event()

    def succeed(self, code: str, state: str) -> None:
        with self._lock:
            self.code = code
            self.state = state
        self._done.set()

    def fail(self, message: str) -> None:
        with self._lock:
            self.error = message
        self._done.set()

    def wait(self, timeout: float | None) -> None:
        self._done.wait(timeout)


class OAuthLoopback:
    """Listen on the rclone redirect URI and exchange the authorization code."""

    def __init__(
        self,
        provider: str,
        client_id: str = "",
        client_secret: str = "",
        *,
        host: str = AUTH_HOST,
        port: int = DEFAULT_REDIRECT_PORT,
        auth_url: str | None = None,
        token_url: str | None = None,
        timeout: float = 600,
        opener: Callable[..., object] | None = None,
        use_pkce: bool = True,
    ) -> None:
        if provider not in {"drive", "onedrive"}:
            raise OAuthError("Authorize provider must be drive or onedrive")
        default_id, default_secret = default_client(provider)
        self.provider = provider
        self.client_id = client_id or default_id
        self.client_secret = client_secret or default_secret
        self.host = host
        self.requested_port = port
        self.auth_url_override = auth_url
        self.token_url = token_url
        self.timeout = timeout
        self.opener = opener
        self.use_pkce = use_pkce
        self.state = _b64url(os.urandom(24))
        self.verifier, self.challenge = make_pkce() if use_pkce else (None, None)
        self.server: _LoopbackServer | None = None
        self._thread: threading.Thread | None = None
        self.redirect = redirect_uri(host, port)
        self.url = ""

    @property
    def port(self) -> int:
        if self.server is not None:
            return int(self.server.server_address[1])
        return self.requested_port

    def authorization_url(self) -> str:
        """Bind the loopback port and return the identity-provider URL."""

        self._start_server()
        params = authorization_params(
            self.provider,
            client_id=self.client_id,
            redirect=self.redirect,
            state=self.state,
            challenge=self.challenge,
        )
        self.url = build_authorization_url(self.provider, params, auth_url=self.auth_url_override)
        log_line(f"oauth {self.provider} redirect {self.redirect} auth {self.url[:120]}")
        return self.url

    def wait(self, timeout: float | None = None) -> str:
        if self.server is None:
            raise OAuthError("Sign-in server has not started")
        deadline = timeout if timeout is not None else self.timeout
        self.server.wait(deadline)
        if self.server.error:
            raise OAuthError(self.server.error)
        if not self.server.code:
            raise OAuthError("Timed out waiting for the browser to finish sign-in")
        if self.server.state and self.server.state != self.state:
            raise OAuthError("OAuth state did not match; the sign-in response was not for this request")
        token = exchange_code(
            self.provider,
            code=self.server.code,
            redirect=self.redirect,
            client_id=self.client_id,
            client_secret=self.client_secret,
            verifier=self.verifier,
            token_url=self.token_url,
            opener=self.opener,
        )
        log_line(f"oauth {self.provider} token received")
        return token

    def close(self) -> None:
        server = self.server
        if server is None:
            return
        self.server = None
        try:
            server.fail("Sign-in was cancelled")
        except Exception:
            pass
        shutdown = threading.Thread(target=server.shutdown, daemon=True)
        shutdown.start()
        shutdown.join(timeout=2)
        try:
            server.server_close()
        except OSError:
            pass

    def _start_server(self) -> None:
        if self.server is not None:
            return
        try:
            server = _LoopbackServer((self.host, self.requested_port))
        except OSError as exc:
            raise OAuthError(
                f"Could not listen on {self.host}:{self.requested_port} for the sign-in redirect: {exc}"
            ) from exc
        actual_port = int(server.server_address[1])
        if self.requested_port not in {0, actual_port}:
            server.server_close()
            raise OAuthError(f"Loopback bound {actual_port}, not {self.requested_port}")
        self.server = server
        self.redirect = redirect_uri(self.host, actual_port)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        thread.start()
        self._thread = thread
        # Brief pause so the listen backlog is up before the browser is opened.
        time.sleep(0.05)
