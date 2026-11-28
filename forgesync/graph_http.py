from __future__ import annotations

import json
import urllib.error
import urllib.request

from forgesync.graph import GraphError

GRAPH_ROOT = "https://graph.microsoft.com/v1.0"


class UrllibGraph:
    """Small Microsoft Graph reader used while adding an account.

    rclone keeps the refresh token and talks to Graph during sync. This client
    is only for the sign-in step that lists drives, sites, and libraries.
    """

    def __init__(self, access_token: str, base: str = GRAPH_ROOT, timeout: float = 30) -> None:
        self._token = access_token
        self._base = base.rstrip("/")
        self._timeout = timeout

    def get_json(self, path: str) -> dict:
        if not path.startswith("/"):
            path = "/" + path
        request = urllib.request.Request(
            self._base + path,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise GraphError(exc.code, body) from exc
        except urllib.error.URLError as exc:
            raise GraphError(0, str(exc.reason)) from exc
        if not isinstance(payload, dict):
            raise GraphError(0, "Microsoft Graph returned a response that was not an object")
        return payload
