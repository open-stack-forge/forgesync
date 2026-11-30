"""Track rclone authorize's localhost callback port and leftover processes."""

from __future__ import annotations

import os
import signal
import socket
import time
from dataclasses import dataclass
from pathlib import Path

AUTH_HOST = "127.0.0.1"
AUTH_PORT = 53682


@dataclass(frozen=True)
class AuthorizeProcess:
    pid: int
    argv: list[str]

    @property
    def command(self) -> str:
        return " ".join(self.argv)


def is_auth_port_busy(host: str = AUTH_HOST, port: int = AUTH_PORT) -> bool:
    """Return True when something is already listening on rclone's callback port.

    Uses connect(), never bind(). Binding here would occupy 53682 and make
    ``rclone authorize`` fail with "address already in use" even when no
    other rclone process exists.
    """

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.25)
    try:
        probe.connect((host, port))
    except ConnectionRefusedError:
        return False
    except OSError:
        return True
    else:
        return True
    finally:
        probe.close()


def is_rclone_authorize(argv: list[str]) -> bool:
    if len(argv) < 2:
        return False
    joined = " ".join(argv).lower()
    program = Path(argv[0]).name.lower()
    if "rclone" not in program and "rclone" not in joined:
        return False
    return any(part == "authorize" for part in argv[1:])


def _cmdline(pid: int) -> list[str]:
    raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]


def list_authorize_processes(*, skip_pids: set[int] | None = None) -> list[AuthorizeProcess]:
    """Return visible ``rclone authorize`` processes from /proc."""

    skip = set(skip_pids or ())
    skip.add(os.getpid())
    found: list[AuthorizeProcess] = []
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return found
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in skip:
            continue
        try:
            argv = _cmdline(pid)
        except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
            continue
        if is_rclone_authorize(argv):
            found.append(AuthorizeProcess(pid=pid, argv=argv))
    return found


def _reap(pid: int) -> None:
    try:
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return


def _pid_running(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except (FileNotFoundError, ProcessLookupError, OSError):
        return False
    try:
        state = stat.split(")", 1)[1].split()[0]
    except IndexError:
        return True
    return state not in {"Z", "X"}


def stop_pids(pids: list[int], timeout: float = 3.0) -> list[int]:
    """SIGTERM then SIGKILL. Return PIDs that are still alive."""

    alive = []
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            alive.append(pid)
        except ProcessLookupError:
            continue
        except PermissionError:
            alive.append(pid)
        _reap(pid)
    deadline = time.time() + timeout
    remaining = [pid for pid in alive if _pid_running(pid)]
    while remaining and time.time() < deadline:
        for pid in remaining:
            _reap(pid)
        remaining = [pid for pid in remaining if _pid_running(pid)]
        if remaining:
            time.sleep(0.05)
    for pid in remaining:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            continue
        except PermissionError:
            continue
        _reap(pid)
    time.sleep(0.05)
    for pid in remaining:
        _reap(pid)
    return [pid for pid in remaining if _pid_running(pid)]


def wait_for_port_free(host: str = AUTH_HOST, port: int = AUTH_PORT, timeout: float = 3.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_auth_port_busy(host, port):
            return True
        time.sleep(0.05)
    return not is_auth_port_busy(host, port)


def bind_error_text(text: str, port: int = AUTH_PORT) -> bool:
    lower = text.lower()
    if "address already in use" in lower:
        return True
    return str(port) in text and "bind" in lower


def format_stale_message(processes: list[AuthorizeProcess], output: str = "") -> str:
    lines = [
        f"rclone could not listen on {AUTH_HOST}:{AUTH_PORT}.",
        "Another sign-in is still running — often a previous ForgeSync or Flatpak attempt.",
    ]
    if processes:
        lines.append("These rclone authorize processes are still running:")
        for item in processes:
            lines.append(f"  pid {item.pid}: {item.command}")
        lines.append("Stop the leftover process and try again?")
    else:
        lines.append(
            "Quit the other ForgeSync window (including the Flatpak) or stop rclone, then try again."
        )
    snippet = output.strip()
    if snippet:
        lines.append("")
        lines.append(snippet[:3000])
    return "\n".join(lines)
