"""Surface GUI exceptions so Add account never fails silently."""

from __future__ import annotations

import traceback
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from PySide6.QtWidgets import QMessageBox, QWidget

from forgesync.applog import log_line, log_path

F = TypeVar("F", bound=Callable[..., Any])


def error_text(exc: BaseException) -> str:
    path = log_path()
    detail = str(exc).strip() or exc.__class__.__name__
    return f"{detail}\n\nA full log is at:\n{path}"


def show_exception(parent: QWidget | None, title: str, exc: BaseException) -> None:
    log_line(f"{title}: {exc!r}")
    log_line(traceback.format_exc())
    QMessageBox.critical(parent, title, error_text(exc))


def guarded(title: str) -> Callable[[F], F]:
    def decorator(fn: F) -> F:
        @wraps(fn)
        def wrapped(self, *args, **kwargs):
            try:
                return fn(self, *args, **kwargs)
            except Exception as exc:
                parent = self if isinstance(self, QWidget) else None
                show_exception(parent, title, exc)
                return None

        return wrapped  # type: ignore[return-value]

    return decorator
