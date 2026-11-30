#!/usr/bin/env python3
"""Load librclone.so and make one RPC call."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forgesync.rclone_lib import RcloneRPC, RcloneRPCError, find_librclone


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lib", default="", help="Path to librclone.so")
    args = parser.parse_args(argv)
    path = args.lib or find_librclone()
    if not path:
        sys.stderr.write("librclone.so not found\n")
        return 1
    handle = RcloneRPC(path)
    try:
        try:
            data = handle.call("core/version", {})
        except RcloneRPCError:
            data = handle.call("config/listremotes", {})
        print(path)
        print(data)
    finally:
        handle.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
