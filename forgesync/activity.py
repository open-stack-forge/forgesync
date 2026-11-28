from __future__ import annotations

import json
from pathlib import Path


def activity_path(directory: Path) -> Path:
    return Path(directory) / "activity.jsonl"


def append_activity(directory: Path, event: dict, max_entries: int = 1000) -> None:
    path = activity_path(directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(lines) > max_entries:
        path.write_text("\n".join(lines[-max_entries:]) + "\n", encoding="utf-8")


def read_activity(directory: Path, limit: int = 300) -> list[dict]:
    path = activity_path(directory)
    if not path.exists():
        return []
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows[-limit:]


def format_activity(event: dict) -> str:
    when = str(event.get("time") or "")
    clock = when[11:16] if len(when) >= 16 else when
    level = str(event.get("level") or "info")
    name = str(event.get("account_name") or "ForgeSync")
    message = str(event.get("message") or "")
    return f"{clock}  {level:<9} {name}  {message}".rstrip()
