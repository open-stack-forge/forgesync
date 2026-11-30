import json
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from forgesync.native_oauth import (
    GOOGLE_AUTH_URL,
    MICROSOFT_AUTH_URL,
    OAuthLoopback,
    authorization_params,
    build_authorization_url,
    default_client,
    make_pkce,
    rclone_token_json,
    redirect_uri,
)


class _TokenHandler(BaseHTTPRequestHandler):
    last_body = b""
    response = {
        "access_token": "ya29.mock",
        "token_type": "Bearer",
        "refresh_token": "1//refresh",
        "expires_in": 3600,
    }

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        _TokenHandler.last_body = self.rfile.read(length)
        payload = json.dumps(self.response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def test_google_authorization_url_is_https_not_localhost_helper():
    verifier, challenge = make_pkce()
    client_id, _secret = default_client("drive")
    params = authorization_params(
        "drive",
        client_id=client_id,
        redirect=redirect_uri(),
        state="abc",
        challenge=challenge,
    )
    url = build_authorization_url("drive", params)
    assert url.startswith(GOOGLE_AUTH_URL)
    assert "127.0.0.1" not in urllib.parse.urlparse(url).netloc
    assert "code_challenge" in url
    assert "access_type=offline" in url
    assert params["redirect_uri"] == "http://127.0.0.1:53682/"


def test_microsoft_authorization_url_uses_rclone_client():
    client_id, _secret = default_client("onedrive")
    params = authorization_params(
        "onedrive",
        client_id=client_id,
        redirect=redirect_uri(),
        state="xyz",
        challenge="challenge",
    )
    url = build_authorization_url("onedrive", params)
    assert url.startswith(MICROSOFT_AUTH_URL)
    assert client_id in url
    assert "Sites.Read.All" in urllib.parse.unquote(url)
    assert "User.Read" in urllib.parse.unquote(url)


def test_loopback_exchanges_code_with_pkce():
    token_server = HTTPServer(("127.0.0.1", 0), _TokenHandler)
    thread = threading.Thread(target=token_server.serve_forever, daemon=True)
    thread.start()
    token_url = f"http://127.0.0.1:{token_server.server_address[1]}/token"
    flow = OAuthLoopback("drive", port=0, token_url=token_url, timeout=5)
    try:
        url = flow.authorization_url()
        assert "accounts.google.com" in url
        urllib.request.urlopen(
            flow.redirect + "?code=native-code&state=" + urllib.parse.quote(flow.state),
            timeout=2,
        ).read()
        token = flow.wait(timeout=5)
        data = json.loads(token)
        assert data["access_token"] == "ya29.mock"
        assert data["refresh_token"] == "1//refresh"
        assert "expiry" in data
        body = urllib.parse.parse_qs(_TokenHandler.last_body.decode("utf-8"))
        assert body["code"] == ["native-code"]
        assert body["code_verifier"] == [flow.verifier]
        assert body["redirect_uri"] == [flow.redirect]
    finally:
        flow.close()
        token_server.shutdown()
        token_server.server_close()


def test_rclone_token_json_shapes_expires_in():
    blob = rclone_token_json(
        {"access_token": "a", "refresh_token": "r", "token_type": "Bearer", "expires_in": 90}
    )
    data = json.loads(blob)
    assert data["access_token"] == "a"
    assert "expiry" in data
    assert "expires_in" not in data
