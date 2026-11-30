import os
import subprocess
import time
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from forgesync.applog import log_line, log_path
from forgesync.authproc import (
    AUTH_PORT,
    is_auth_port_busy,
    is_rclone_authorize,
    list_authorize_processes,
    stop_pids,
    wait_for_port_free,
)
from forgesync.config import Store
from forgesync.gui.add_account import AddAccountDialog
from forgesync.gui.jobs import CapturedRun
from forgesync.gui.main_window import MainWindow
from forgesync.oauth import extract_auth_url


NOTICE = (
    "2026/11/30 12:00:29 NOTICE: Please go to the following link: "
    "http://127.0.0.1:53682/auth?state=abc123\n"
)
GOOGLE_URL = "https://accounts.google.com/o/oauth2/auth?client_id=test&state=abc"


def _wait_until(qapp: QApplication, predicate, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        qapp.processEvents()
        if predicate():
            return
        time.sleep(0.05)
    qapp.processEvents()


def _fake_rclone(path: Path, notice: str = NOTICE) -> Path:
    path.write_text(
        "#!/bin/sh\n"
        f"printf '%s' '{notice.rstrip()}' >&2\n"
        "printf '\\n' >&2\n"
        "exec sleep 30\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def _holding_rclone(path: Path) -> Path:
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import socket, time\n"
        "sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
        f"sock.bind(('127.0.0.1', {AUTH_PORT}))\n"
        "sock.listen(1)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


class FakeFlow:
    def __init__(self, provider, client_id="", client_secret="", **_kwargs) -> None:
        self.provider = provider
        self.redirect = "http://127.0.0.1:53682/"
        self._stop = False
        self.closed = False

    def authorization_url(self) -> str:
        return GOOGLE_URL

    def wait(self, timeout=None) -> str:
        while not self._stop:
            time.sleep(0.05)
        raise RuntimeError("cancelled")

    def close(self) -> None:
        self._stop = True
        self.closed = True


def boom_factory(*_args, **_kwargs):
    raise RuntimeError("oauth exploded")


def test_extract_auth_url_from_rclone_notice():
    url = extract_auth_url(NOTICE)
    assert url == "http://127.0.0.1:53682/auth?state=abc123"
    assert extract_auth_url("http://localhost:53682/auth?state=xyz") == "http://localhost:53682/auth?state=xyz"
    assert extract_auth_url("no link here") is None


def test_log_line_writes_xdg_state(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    log_line("hello from test")
    text = log_path().read_text(encoding="utf-8")
    assert "hello from test" in text
    assert log_path() == tmp_path / "state" / "forgesync" / "forgesync.log"


def test_port_probe_never_binds_callback_port(monkeypatch):
    import socket as socket_mod

    original_bind = socket_mod.socket.bind
    binds: list[object] = []

    def tracking_bind(self, address):
        binds.append(address)
        return original_bind(self, address)

    monkeypatch.setattr(socket_mod.socket, "bind", tracking_bind)
    is_auth_port_busy()
    assert all(not (isinstance(address, tuple) and len(address) >= 2 and address[1] == AUTH_PORT) for address in binds)


def test_port_probe_leaves_port_free_for_rclone():
    if is_auth_port_busy():
        return
    import socket as socket_mod

    holder = socket_mod.socket(socket_mod.AF_INET, socket_mod.SOCK_STREAM)
    try:
        holder.bind(("127.0.0.1", AUTH_PORT))
        holder.listen(1)
    finally:
        holder.close()


def test_is_rclone_authorize_ignores_bisync():
    assert is_rclone_authorize(["/opt/forgesync/bin/rclone", "authorize", "drive"])
    assert is_rclone_authorize(["/app/bin/rclone", "authorize", "onedrive", "--auth-no-open-browser"])
    assert not is_rclone_authorize(["rclone", "bisync", "/data", "remote:"])
    assert not is_rclone_authorize(["rclone", "version"])


def test_stop_authorize_pids_releases_port(tmp_path: Path):
    binary = _holding_rclone(tmp_path / "rclone")
    proc = subprocess.Popen([str(binary), "authorize", "drive"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not is_auth_port_busy():
            time.sleep(0.05)
        assert is_auth_port_busy()
        found = list_authorize_processes()
        assert proc.pid in [item.pid for item in found]
        leftover = stop_pids([proc.pid])
        proc.wait(timeout=2)
        leftover = [pid for pid in leftover if Path(f"/proc/{pid}").exists()]
        assert leftover == []
        assert wait_for_port_free()
        assert not is_auth_port_busy()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)


def test_captured_run_emits_stderr_before_exit(qapp: QApplication, tmp_path: Path):
    binary = _fake_rclone(tmp_path / "rclone")
    chunks: list[str] = []
    finished: list[int] = []
    job = CapturedRun([str(binary), "authorize", "drive"], None)
    job.chunk.connect(lambda text: chunks.append(text))
    job.done.connect(lambda code, _out, _err: finished.append(code))
    job.start()
    _wait_until(qapp, lambda: bool(extract_auth_url("".join(chunks))))
    assert extract_auth_url("".join(chunks))
    assert finished == []
    job.stop()
    _wait_until(qapp, lambda: not job.running())
    assert not job.running()
    assert finished == []


def test_sign_in_shows_https_url_and_opens_browser(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    opened: list[str] = []
    boxes: list[str] = []
    monkeypatch.setattr("forgesync.gui.add_account.open_target", lambda url: opened.append(url) or True)
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.critical",
        lambda *args, **kwargs: boxes.append(str(args)),
    )
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, None, oauth_factory=FakeFlow)
    dialog.show()
    qapp.processEvents()
    dialog.google_button.click()
    qapp.processEvents()
    dialog._google_sign_in()
    _wait_until(qapp, lambda: bool(dialog._auth_url))
    assert dialog._auth_url == GOOGLE_URL
    assert dialog.auth_url_edit.text() == dialog._auth_url
    assert opened == [GOOGLE_URL]
    assert "authorize url" in log_path().read_text(encoding="utf-8")
    dialog.close()
    qapp.processEvents()
    assert dialog._oauth is None or dialog._oauth.closed


def test_sign_in_exception_shows_dialog_with_log_path(qapp: QApplication, tmp_path: Path, monkeypatch):
    boxes: list[str] = []
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.critical",
        lambda _parent, title, text: boxes.append(f"{title}\n{text}"),
    )
    monkeypatch.setattr(
        "forgesync.gui.errors.QMessageBox.critical",
        lambda _parent, title, text: boxes.append(f"{title}\n{text}"),
    )
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, None, oauth_factory=boom_factory)
    dialog.show()
    qapp.processEvents()
    dialog._google_sign_in_clicked()
    qapp.processEvents()
    assert boxes
    assert "oauth exploded" in boxes[-1]
    assert str(log_path()) in boxes[-1]
    dialog.close()


def test_add_account_button_shows_error_on_exception(qapp: QApplication, tmp_path: Path, monkeypatch):
    boxes: list[str] = []
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(
        "forgesync.gui.errors.QMessageBox.critical",
        lambda _parent, title, text: boxes.append(f"{title}\n{text}"),
    )

    def boom(*_args, **_kwargs):
        raise RuntimeError("dialog exploded")

    monkeypatch.setattr("forgesync.gui.main_window.AddAccountDialog", boom)
    store = Store(tmp_path / "config")
    store.load()
    window = MainWindow(store, enable_tray=False, probe_rclone=False)
    window.show()
    qapp.processEvents()
    window._open_add_account_clicked()
    qapp.processEvents()
    assert boxes
    assert "dialog exploded" in boxes[-1]
    assert str(log_path()) in boxes[-1]
    window._quitting = True
    window.close()


def test_dialog_close_stops_oauth(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setattr("forgesync.gui.add_account.open_target", lambda _url: True)
    monkeypatch.setattr("forgesync.gui.add_account.QMessageBox.critical", lambda *args, **kwargs: None)
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, None, oauth_factory=FakeFlow)
    dialog.show()
    qapp.processEvents()
    dialog._google_sign_in()
    _wait_until(qapp, lambda: dialog._oauth is not None)
    flow = dialog._oauth
    dialog.close()
    qapp.processEvents()
    assert flow is not None and flow.closed


def test_busy_port_offers_to_stop_leftover(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setattr("forgesync.gui.add_account.open_target", lambda _url: True)
    monkeypatch.setattr("forgesync.gui.add_account.QMessageBox.critical", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    holder = _holding_rclone(tmp_path / "stale-rclone")
    proc = subprocess.Popen([str(holder), "authorize", "drive"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not is_auth_port_busy():
            time.sleep(0.05)
        assert is_auth_port_busy()
        store = Store(tmp_path / "config")
        store.load()
        dialog = AddAccountDialog(store, str(tmp_path / "rclone"), oauth_factory=FakeFlow)
        dialog.show()
        qapp.processEvents()
        assert dialog._offer_stop_stale("bind: address already in use")
        proc.wait(timeout=2)
        assert proc.poll() is not None
        assert not is_auth_port_busy()
        dialog.close()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
