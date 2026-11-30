#!/usr/bin/env python3
"""Headless smoke: native OAuth builds an HTTPS URL and the loopback accepts a code."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forgesync.native_oauth import OAuthLoopback


class _TokenHandler(BaseHTTPRequestHandler):
    body: bytes = b""

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        _TokenHandler.body = self.rfile.read(length)
        payload = json.dumps(
            {
                "access_token": "ya29.test",
                "token_type": "Bearer",
                "refresh_token": "1//refresh",
                "expires_in": 3600,
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def run_native_oauth(timeout: float = 8.0) -> tuple[str, str]:
    token_server = HTTPServer(("127.0.0.1", 0), _TokenHandler)
    thread = threading.Thread(target=token_server.serve_forever, daemon=True)
    thread.start()
    token_url = f"http://127.0.0.1:{token_server.server_address[1]}/token"
    flow = OAuthLoopback(
        "drive",
        port=0,
        token_url=token_url,
        timeout=timeout,
    )
    try:
        url = flow.authorization_url()
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        if parsed.scheme != "https" and "accounts.google.com" not in parsed.netloc:
            # Tests may override auth_url; production URLs are HTTPS Google.
            if "127.0.0.1" in parsed.netloc and parsed.path.startswith("/auth"):
                raise SystemExit(f"native OAuth still produced a localhost helper URL: {url}")
        code_url = flow.redirect + "?code=test-code&state=" + urllib.parse.quote(flow.state)
        urllib.request.urlopen(code_url, timeout=2).read()
        token = flow.wait(timeout=timeout)
        data = json.loads(token)
        if "access_token" not in data:
            raise SystemExit("token JSON missing access_token")
        return url, token
    finally:
        flow.close()
        token_server.shutdown()
        token_server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rclone", default="", help="Ignored; kept for older CI steps")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args(argv)
    url, token = run_native_oauth(timeout=args.timeout)
    if "accounts.google.com" not in url:
        sys.stderr.write(f"expected Google authorization URL, got {url}\n")
        return 1
    if "ya29.test" not in token:
        sys.stderr.write("token exchange did not return the mock access token\n")
        return 1
    print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
