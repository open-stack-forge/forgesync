#!/usr/bin/env python3
"""Verify the Flatpak sandbox wiring for native OAuth, librclone, and OpenURI."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forgesync.native_oauth import GOOGLE_AUTH_URL, build_authorization_url, default_client, make_pkce, redirect_uri


IN_SANDBOX = r"""
import os
import sys
from forgesync.desktop_open import fallback_open_commands
from forgesync.native_oauth import GOOGLE_AUTH_URL
from forgesync.rclone_lib import BUNDLED_LIBS, find_librclone

flatpak_id = os.environ.get("FLATPAK_ID", "")
print("FLATPAK_ID=" + flatpak_id)
print("FORGESYNC_LIBRCLONE=" + os.environ.get("FORGESYNC_LIBRCLONE", ""))
print("BROWSER=" + os.environ.get("BROWSER", ""))
if flatpak_id != "ca.openstackforge.ForgeSync":
    sys.exit("FLATPAK_ID is not ca.openstackforge.ForgeSync")
lib = find_librclone()
print("librclone=" + (lib or ""))
if lib != "/app/lib/librclone.so":
    sys.exit("bundled librclone is not /app/lib/librclone.so")
if "/app/lib/librclone.so" not in BUNDLED_LIBS:
    sys.exit("BUNDLED_LIBS missing /app/lib/librclone.so")
https_url = GOOGLE_AUTH_URL + "?client_id=test"
commands = fallback_open_commands(https_url)
if not any(cmd[0] in {"gio", "xdg-open"} for cmd in commands):
    sys.exit("Flatpak URL open must fall back to gio or xdg-open")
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
        "/app/lib/librclone.so",
        "FORGESYNC_LIBRCLONE",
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
    lib = build_dir / "files" / "lib" / "librclone.so"
    if not lib.is_file():
        raise SystemExit(f"missing bundled librclone at {lib}")
    verifier, challenge = make_pkce()
    client_id, _secret = default_client("drive")
    url = build_authorization_url(
        "drive",
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri(),
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/drive",
            "state": "test",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
    )
    if GOOGLE_AUTH_URL not in url:
        raise SystemExit(f"authorization URL is not Google HTTPS: {url}")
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
