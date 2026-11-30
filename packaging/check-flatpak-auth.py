#!/usr/bin/env python3
"""Verify the Flatpak sandbox wiring for rclone authorize and the OpenURI portal."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forgesync.oauth import extract_auth_url


IN_SANDBOX = r"""
import os
import sys
from forgesync.desktop_open import open_argv
from forgesync.rclone_cmd import BUNDLED_CANDIDATES, build_authorize_command, find_rclone

flatpak_id = os.environ.get("FLATPAK_ID", "")
rclone = find_rclone()
print("FLATPAK_ID=" + flatpak_id)
print("rclone=" + (rclone or ""))
print("BROWSER=" + os.environ.get("BROWSER", ""))
if flatpak_id != "ca.openstackforge.ForgeSync":
    sys.exit("FLATPAK_ID is not ca.openstackforge.ForgeSync")
if rclone != "/app/bin/rclone":
    sys.exit("bundled rclone is not /app/bin/rclone")
if "/app/bin/rclone" not in BUNDLED_CANDIDATES:
    sys.exit("BUNDLED_CANDIDATES missing /app/bin/rclone")
command = build_authorize_command(rclone, "drive")
if command[:3] != [rclone, "authorize", "drive"]:
    sys.exit("authorize command is wrong")
if "--auth-no-open-browser" not in command:
    sys.exit("authorize must not open a second browser itself")
opened = open_argv("http://127.0.0.1:53682/auth?state=test", flatpak=True)
if opened != ["xdg-open", "http://127.0.0.1:53682/auth?state=test"]:
    sys.exit("Flatpak URL open must use xdg-open for the OpenURI portal")
if os.environ.get("BROWSER") != "xdg-open":
    sys.exit("BROWSER must be xdg-open inside the sandbox")
print("sandbox-auth-ok")
"""


def _assert_manifest(manifest: Path) -> None:
    text = manifest.read_text(encoding="utf-8")
    for required in (
        "--share=network",
        "--talk-name=org.freedesktop.portal.Desktop",
        "--talk-name=org.freedesktop.portal.OpenURI",
        "--env=BROWSER=xdg-open",
        "/app/bin/rclone",
    ):
        if required not in text:
            raise SystemExit(f"manifest missing {required}")


def _assert_metadata(build_dir: Path) -> None:
    metadata = build_dir / "metadata"
    if not metadata.is_file():
        return
    text = metadata.read_text(encoding="utf-8")
    if "shared=network" not in text and "shared=ipc;network" not in text and "network" not in text:
        raise SystemExit("build metadata does not share the network namespace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", default="build")
    parser.add_argument("--manifest", default="packaging/ca.openstackforge.ForgeSync.yml")
    parser.add_argument("--skip-run", action="store_true")
    args = parser.parse_args(argv)
    manifest = Path(args.manifest)
    build_dir = Path(args.build_dir)
    _assert_manifest(manifest)
    rclone = build_dir / "files" / "bin" / "rclone"
    if not rclone.is_file():
        raise SystemExit(f"missing bundled rclone at {rclone}")
    authorize = subprocess.run(
        [sys.executable, str(ROOT / "packaging" / "check-authorize.py"), "--rclone", str(rclone)],
        check=False,
        text=True,
        capture_output=True,
    )
    combined = f"{authorize.stdout}\n{authorize.stderr}"
    url = extract_auth_url(combined)
    if authorize.returncode != 0 or not url:
        sys.stderr.write(combined or "(no rclone output)\n")
        raise SystemExit("bundled rclone authorize did not print a localhost URL")
    print(url)
    _assert_metadata(build_dir)
    if args.skip_run:
        return 0
    result = subprocess.run(
        [
            "flatpak-builder",
            "--run",
            str(build_dir),
            str(manifest),
            "python3",
            "-c",
            IN_SANDBOX,
        ],
        check=False,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit("flatpak-builder --run sandbox checks failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
