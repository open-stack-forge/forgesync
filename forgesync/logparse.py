from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

_TEXT_RE = re.compile(
    r"^(?:(?P<time>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})\s+)?"
    r"(?P<level>DEBUG|INFO|NOTICE|WARNING|ERROR|CRITICAL)\s+:\s+(?P<msg>.*)$"
)
_CONFLICT_FLAG_RE = re.compile(r"conflict-(?:resolve|loser|suffix)", re.IGNORECASE)
_CONFLICT_WORD_RE = re.compile(r"\bconflicts?\b", re.IGNORECASE)
_TRANSFER_RE = re.compile(r":\s+.*(Copied|Moved|Deleted)\b")


@dataclass
class LogEvent:
    level: str
    message: str
    when: str | None = None
    kind: str = "info"
    object_path: str = ""


@dataclass
class RunReport:
    events: list[LogEvent] = field(default_factory=list)
    success: bool = False
    conflicts: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    needs_resync: bool = False
    transferred: int = 0
    summary: str = ""


def push_stream(buffer: str, chunk: str) -> tuple[str, list[str]]:
    """Split a process chunk into complete lines, keeping a partial tail."""

    buffer += chunk.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    while "\n" in buffer:
        line, buffer = buffer.split("\n", 1)
        lines.append(line)
    return buffer, lines


def parse_line(line: str) -> LogEvent | None:
    text = line.strip()
    if not text:
        return None
    if text.startswith("{") and text.endswith("}"):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and "msg" in payload:
            message = str(payload.get("msg") or "")
            level = str(payload.get("level") or "info")
            when = payload.get("time")
            obj = str(payload.get("object") or "")
            if obj and obj not in message:
                message = f"{obj}: {message}"
            return LogEvent(
                level=level,
                message=message,
                when=str(when) if when else None,
                kind=classify(level, message),
                object_path=obj,
            )
    match = _TEXT_RE.match(text)
    if match:
        message = match.group("msg")
        level = match.group("level")
        return LogEvent(
            level=level,
            message=message,
            when=match.group("time"),
            kind=classify(level, message),
        )
    return None


def classify(level: str, message: str) -> str:
    low = message.lower()
    if "bisync successful" in low:
        return "success"
    if any(token in low for token in ("must run --resync", "bisync aborted", "bisync critical error")):
        return "resync_required"
    if _is_conflict(message):
        return "conflict"
    if _TRANSFER_RE.search(message):
        return "transferred"
    lowered = level.lower()
    if lowered in {"error", "critical"}:
        return "error"
    if lowered in {"warning", "notice"}:
        return "warning"
    return "info"


def _is_conflict(message: str) -> bool:
    if _CONFLICT_FLAG_RE.search(message):
        return False
    return _CONFLICT_WORD_RE.search(message) is not None


def conflict_subject(message: str) -> str:
    prefixed = re.match(r"(.+?):\s+.*\bconflict\b", message, re.IGNORECASE)
    if prefixed and "conflict" not in prefixed.group(1).lower():
        return prefixed.group(1).strip().strip("\"'")
    match = re.search(r"(?i)\bconflict:?\s+(.+)$", message)
    if match:
        return match.group(1).strip().strip("\"'")
    return message.strip()


def report_from_output(lines: list[str], exit_code: int) -> RunReport:
    events = [event for line in lines if (event := parse_line(line)) is not None]
    conflicts: list[str] = []
    errors: list[str] = []
    transferred = 0
    needs_resync = False
    success_line = False
    for event in events:
        if event.kind == "success":
            success_line = True
        elif event.kind == "resync_required":
            needs_resync = True
            errors.append(event.message)
        elif event.kind == "conflict":
            subject = conflict_subject(event.message)
            if subject not in conflicts:
                conflicts.append(subject)
        elif event.kind == "error":
            errors.append(event.message)
        elif event.kind == "transferred":
            transferred += 1
    success = exit_code == 0 and success_line
    if success:
        needs_resync = False
    if success and conflicts:
        summary = f"Sync finished with {len(conflicts)} conflict(s)"
    elif success:
        summary = "Sync finished"
    elif errors:
        summary = errors[-1]
    else:
        summary = f"rclone exited {exit_code}"
    if success and transferred:
        summary = f"{summary} ({transferred} file ops)"
    return RunReport(
        events=events,
        success=success,
        conflicts=conflicts,
        errors=errors,
        needs_resync=needs_resync,
        transferred=transferred,
        summary=summary,
    )
