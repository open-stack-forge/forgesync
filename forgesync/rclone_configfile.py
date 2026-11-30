"""Read and write rclone remotes in rclone.conf without spawning rclone."""

from __future__ import annotations

import configparser
import os
from pathlib import Path


def rclone_config_path() -> Path:
    env = os.environ.get("RCLONE_CONFIG")
    if env:
        return Path(env).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "rclone" / "rclone.conf"


def _parser() -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[method-assign]
    return parser


def load_config(path: Path | None = None) -> configparser.ConfigParser:
    parser = _parser()
    target = path or rclone_config_path()
    if target.is_file():
        parser.read(target, encoding="utf-8")
    return parser


def write_remote(name: str, values: dict[str, str], *, path: Path | None = None) -> Path:
    target = path or rclone_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    parser = load_config(target)
    if parser.has_section(name):
        parser.remove_section(name)
    parser.add_section(name)
    for key, value in values.items():
        parser.set(name, key, value)
    with target.open("w", encoding="utf-8") as handle:
        parser.write(handle)
    return target


def delete_remote(name: str, *, path: Path | None = None) -> None:
    target = path or rclone_config_path()
    parser = load_config(target)
    if parser.has_section(name):
        parser.remove_section(name)
        with target.open("w", encoding="utf-8") as handle:
            parser.write(handle)


def dump_remotes(*, path: Path | None = None) -> dict[str, dict[str, str]]:
    parser = load_config(path)
    return {section: dict(parser.items(section)) for section in parser.sections()}
