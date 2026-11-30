#!/usr/bin/env python3
"""Headless smoke test: rclone authorize must print a localhost sign-in URL."""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forgesync.authproc import is_auth_port_busy, list_authorize_processes, stop_pids, wait_for_port_free
from forgesync.oauth import extract_auth_url


def _read_stream(stream, chunks: list[str], proc: subprocess.Popen) -> None:
    try:
        while True:
            piece = stream.read(256)
            if not piece:
                break
            chunks.append(piece)
            if extract_auth_url("".join(chunks)):
                proc.kill()
                break
    except OSError:
        return


def _clear_stale_authorize() -> None:
    if not is_auth_port_busy():
        return
    pids = [item.pid for item in list_authorize_processes()]
    if pids:
        stop_pids(pids)
    wait_for_port_free(timeout=3.0)


def run_authorize(rclone: str, *, provider: str = "drive", timeout: float = 8.0) -> tuple[int, str]:
    _clear_stale_authorize()
    proc = subprocess.Popen(
        [rclone, "authorize", provider, "--auth-no-open-browser"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    chunks: list[str] = []
    threads = [
        threading.Thread(target=_read_stream, args=(proc.stdout, chunks, proc), daemon=True),
        threading.Thread(target=_read_stream, args=(proc.stderr, chunks, proc), daemon=True),
    ]
    for thread in threads:
        thread.start()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if extract_auth_url("".join(chunks)):
            break
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    if proc.poll() is None:
        proc.kill()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.terminate()
    for thread in threads:
        thread.join(timeout=1)
    leftover_out, leftover_err = proc.communicate()
    if leftover_out:
        chunks.append(leftover_out)
    if leftover_err:
        chunks.append(leftover_err)
    return proc.returncode if proc.returncode is not None else -1, "".join(chunks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rclone", required=True, help="Path to the rclone binary")
    parser.add_argument("--provider", default="drive", choices=("drive", "onedrive"))
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args(argv)
    _code, output = run_authorize(args.rclone, provider=args.provider, timeout=args.timeout)
    url = extract_auth_url(output)
    if url:
        print(url)
        return 0
    sys.stderr.write("rclone authorize did not print a localhost sign-in URL\n")
    sys.stderr.write(output or "(no output)\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
