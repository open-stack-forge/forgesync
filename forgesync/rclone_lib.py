"""ctypes wrapper around librclone (rclone's c-shared library)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from forgesync.applog import log_line

BUNDLED_LIBS = (
    "/app/lib/librclone.so",
    "/opt/forgesync/lib/librclone.so",
)


class RcloneUnavailable(Exception):
    """librclone is not on disk or failed to load."""


class RcloneRPCError(Exception):
    def __init__(self, status: int, output: str) -> None:
        self.status = status
        self.output = output
        super().__init__(output or f"rclone RPC failed with status {status}")


def find_librclone(explicit: str = "") -> str | None:
    env = explicit or os.environ.get("FORGESYNC_LIBRCLONE", "")
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env).expanduser())
    candidates.extend(Path(item) for item in BUNDLED_LIBS)
    for path in candidates:
        if path.is_file() and os.access(path, os.R_OK):
            return str(path)
    return None


class RcloneRPC:
    """One loaded librclone handle. Initialize once; RPC is serialized."""

    def __init__(self, path: str) -> None:
        import ctypes

        self.path = path
        self._lock = threading.Lock()
        lib = ctypes.CDLL(path)
        self._lib = lib

        class Result(ctypes.Structure):
            _fields_ = [("Output", ctypes.c_void_p), ("Status", ctypes.c_int)]

        lib.RcloneInitialize.restype = None
        lib.RcloneFinalize.restype = None
        lib.RcloneRPC.restype = Result
        lib.RcloneRPC.argtypes = (ctypes.c_char_p, ctypes.c_char_p)
        lib.RcloneFreeString.argtypes = (ctypes.c_void_p,)
        lib.RcloneFreeString.restype = None
        self._Result = Result
        lib.RcloneInitialize()
        log_line(f"librclone loaded {path}")

    def close(self) -> None:
        try:
            self._lib.RcloneFinalize()
        except Exception:
            pass

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        import ctypes

        payload = json.dumps(params or {}, separators=(",", ":"), ensure_ascii=False)
        with self._lock:
            result = self._lib.RcloneRPC(method.encode("utf-8"), payload.encode("utf-8"))
            output = ""
            if result.Output:
                raw = ctypes.cast(result.Output, ctypes.c_char_p).value
                output = raw.decode("utf-8") if raw else ""
                self._lib.RcloneFreeString(result.Output)
        if result.Status != 200:
            raise RcloneRPCError(int(result.Status), output)
        if not output:
            return {}
        try:
            data = json.loads(output)
        except json.JSONDecodeError as exc:
            raise RcloneRPCError(result.Status, output) from exc
        if isinstance(data, dict):
            return data
        return {"result": data}


_HANDLE: RcloneRPC | None = None
_HANDLE_LOCK = threading.Lock()


def load_librclone(path: str | None = None) -> RcloneRPC:
    global _HANDLE
    with _HANDLE_LOCK:
        if _HANDLE is not None:
            return _HANDLE
        found = path or find_librclone()
        if not found:
            raise RcloneUnavailable("librclone.so is not installed")
        _HANDLE = RcloneRPC(found)
        return _HANDLE


def available() -> bool:
    try:
        load_librclone()
        return True
    except (RcloneUnavailable, OSError):
        return False


def rpc(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return load_librclone().call(method, params)
