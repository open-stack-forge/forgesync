"""Watch local sync folders and report real file changes."""

from __future__ import annotations

import os
from collections.abc import Callable

from forgesync.instant import should_ignore_watch_path

ChangeCallback = Callable[[str, str], None]


class FolderWatch:
    """One recursive watch per account folder.

    The callback may run on the watchdog thread. Callers that touch Qt should
    hop back to the GUI thread.
    """

    def __init__(self, on_change: ChangeCallback, *, polling: bool = False) -> None:
        self._on_change = on_change
        self._polling = polling
        self._roots: dict[str, str] = {}
        self._observer = None

    def replace(self, folders: dict[str, str]) -> None:
        self.stop()
        usable = {account_id: os.path.normpath(path) for account_id, path in folders.items() if path and os.path.isdir(path)}
        self._roots = usable
        if not usable:
            return
        observer = self._make_observer()
        handler = _Handler(self)
        for path in usable.values():
            observer.schedule(handler, path, recursive=True)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        observer = self._observer
        self._observer = None
        self._roots = {}
        if observer is not None:
            observer.stop()
            observer.join(timeout=2)

    def account_for(self, path: str) -> str | None:
        norm = os.path.normpath(path)
        best: str | None = None
        best_len = -1
        for account_id, root in self._roots.items():
            if norm == root or norm.startswith(root + os.sep):
                if len(root) > best_len:
                    best = account_id
                    best_len = len(root)
        return best

    def handle_path(self, path: str) -> None:
        if should_ignore_watch_path(path):
            return
        account_id = self.account_for(path)
        if account_id:
            self._on_change(account_id, path)

    def _make_observer(self):
        from watchdog.observers import Observer
        from watchdog.observers.polling import PollingObserver

        if self._polling:
            return PollingObserver(timeout=0.2)
        return Observer()


class _Handler:
    """Watchdog event handler. Subclass is applied lazily so imports stay light."""

    def __new__(cls, watch: FolderWatch):
        from watchdog.events import FileSystemEventHandler

        class Handler(FileSystemEventHandler):
            def __init__(self, owner: FolderWatch) -> None:
                super().__init__()
                self._owner = owner

            def on_any_event(self, event) -> None:
                path = getattr(event, "dest_path", None) or getattr(event, "src_path", "")
                self._owner.handle_path(str(path))

        return Handler(watch)
