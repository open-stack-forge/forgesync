from __future__ import annotations

from pathlib import Path

from forgesync.rclone_cmd import MIN_RCLONE, parse_rclone_version, version_is_supported


def parse_os_release(text: str) -> dict[str, str]:
    info: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        info[key.strip()] = value.strip().strip('"').strip("'")
    return info


def suggested_install_command(os_release: str) -> str:
    info = parse_os_release(os_release)
    blob = f"{info.get('ID', '')} {info.get('ID_LIKE', '')}".lower()
    if any(token in blob for token in ("debian", "ubuntu", "mint", "pop")):
        return "sudo apt install rclone"
    if any(token in blob for token in ("fedora", "rhel", "centos", "rocky", "alma")):
        return "sudo dnf install rclone"
    if any(token in blob for token in ("arch", "manjaro", "endeavouros")):
        return "sudo pacman -S rclone"
    if any(token in blob for token in ("opensuse", "suse", "sles")):
        return "sudo zypper install rclone"
    if "alpine" in blob:
        return "sudo apk add rclone"
    return "Install rclone 1.66 or newer from https://rclone.org/install/"


def read_os_release(path: Path | None = None) -> str:
    candidate = path or Path("/etc/os-release")
    try:
        return candidate.read_text(encoding="utf-8")
    except OSError:
        return ""


def rclone_guidance(*, found: bool, version_text: str = "", os_release: str = "") -> str:
    requirement = (
        f"ForgeSync needs rclone {MIN_RCLONE[0]}.{MIN_RCLONE[1]} or newer "
        "for two-way sync and conflict copies."
    )
    if not found:
        command = suggested_install_command(os_release)
        return (
            "rclone is not installed, so two-way sync is unavailable until it is.\n"
            f"{requirement}\n"
            f"Suggested install: {command}"
        )
    version = parse_rclone_version(version_text)
    if version is None:
        return f"rclone was found, but its version could not be read. {requirement}"
    if not version_is_supported(version):
        rendered = ".".join(str(part) for part in version)
        command = suggested_install_command(os_release)
        return (
            f"rclone {rendered} is older than ForgeSync can use.\n"
            f"{requirement}\n"
            f"Suggested upgrade: {command}"
        )
    return ""
