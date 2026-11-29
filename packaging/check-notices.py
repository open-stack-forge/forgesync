#!/usr/bin/env python3
"""Confirm THIRD_PARTY_NOTICES.md covers vendored packages and is inside builds."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SKIP_DISTS = {"forgesync"}
NOTICE_PATHS = (
    "opt/forgesync/share/doc/THIRD_PARTY_NOTICES.md",
    "usr/share/doc/forgesync/THIRD_PARTY_NOTICES.md",
    "app/share/doc/forgesync/THIRD_PARTY_NOTICES.md",
)


def fold(text: str) -> str:
    return text.lower().replace("_", "-")


def dist_names(lib_dir: Path) -> list[str]:
    names: list[str] = []
    for meta in sorted(lib_dir.glob("*.dist-info/METADATA")):
        for line in meta.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Name:"):
                names.append(line.split(":", 1)[1].strip())
                break
    return names


def missing_from_notices(names: list[str], notices: str) -> list[str]:
    folded = fold(notices)
    missing = []
    for name in names:
        if name.lower() in SKIP_DISTS:
            continue
        if fold(name) not in folded:
            missing.append(name)
    return missing


def list_deb_members(deb: Path) -> str:
    return subprocess.check_output(["dpkg-deb", "-c", str(deb)], text=True)


def list_rpm_members(rpm: Path) -> str:
    try:
        return subprocess.check_output(["rpm", "-qlp", str(rpm)], text=True)
    except FileNotFoundError as exc:
        raise FileNotFoundError("rpm is not installed") from exc


def package_has_notices(listing: str) -> bool:
    return any(path in listing for path in NOTICE_PATHS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notices", type=Path, required=True)
    parser.add_argument("--lib", type=Path, help="pip --target directory to scan")
    parser.add_argument("--deb", type=Path, nargs="*", default=[])
    parser.add_argument("--rpm", type=Path, nargs="*", default=[])
    parser.add_argument("--package-dir", type=Path, help="Directory of built .deb/.rpm files")
    args = parser.parse_args(argv)

    notices_path = args.notices
    if not notices_path.is_file():
        print(f"missing notices file: {notices_path}", file=sys.stderr)
        return 1
    notices = notices_path.read_text(encoding="utf-8")
    for required in ("rclone", "Nick Craig-Wood", "PySide6-Essentials", "PySide6-Addons", "shiboken6", "watchdog", "LGPL", "Apache"):
        if required.lower() not in notices.lower() and fold(required) not in fold(notices):
            print(f"notices file does not mention {required}", file=sys.stderr)
            return 1

    errors: list[str] = []
    if args.lib:
        names = dist_names(args.lib)
        if not names:
            errors.append(f"no dist-info METADATA under {args.lib}")
        missing = missing_from_notices(names, notices)
        if missing:
            errors.append("notices file is missing: " + ", ".join(missing))

    debs = list(args.deb)
    rpms = list(args.rpm)
    if args.package_dir:
        debs.extend(sorted(args.package_dir.glob("*.deb")))
        rpms.extend(sorted(args.package_dir.glob("*.rpm")))
    inspected = 0
    for deb in debs:
        listing = list_deb_members(deb)
        inspected += 1
        if not package_has_notices(listing):
            errors.append(f"{deb.name} does not contain THIRD_PARTY_NOTICES.md")
        if "THIRD_PARTY_LICENSES" not in listing and "licenses/LGPL-3.0.txt" not in listing:
            errors.append(f"{deb.name} does not contain third-party licence texts")
    for rpm in rpms:
        try:
            listing = list_rpm_members(rpm)
        except FileNotFoundError:
            break
        inspected += 1
        if not package_has_notices(listing):
            errors.append(f"{rpm.name} does not contain THIRD_PARTY_NOTICES.md")
    if (debs or rpms) and inspected == 0:
        errors.append("could not inspect built packages for THIRD_PARTY_NOTICES.md")

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
