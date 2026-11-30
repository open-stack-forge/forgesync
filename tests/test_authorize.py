import importlib.util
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
from forgesync.oauth import extract_auth_url


NOTICE = (
    "2026/11/30 12:00:29 NOTICE: Please go to the following link: "
    "http://127.0.0.1:53682/auth?state=abc123\n"
)


def _load_check_authorize():
    path = Path(__file__).resolve().parents[1] / "packaging" / "check-authorize.py"
    spec = importlib.util.spec_from_file_location("check_authorize", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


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
        "import socket, sys, time\n"
        "sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
        f"sock.bind(('127.0.0.1', {AUTH_PORT}))\n"
        "sock.listen(1)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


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
        leftover = [pid for pid in leftover if Path(f"/proc/{pid}/cmdline").exists()]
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


def test_sign_in_shows_url_and_opens_browser(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    opened: list[str] = []
    boxes: list[str] = []
    monkeypatch.setattr("forgesync.gui.add_account.open_target", lambda url: opened.append(url) or True)
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.critical",
        lambda *args, **kwargs: boxes.append(str(args)),
    )
    binary = _fake_rclone(tmp_path / "rclone")
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, str(binary))
    dialog.show()
    qapp.processEvents()
    dialog.google_button.click()
    qapp.processEvents()
    dialog._google_sign_in()
    _wait_until(qapp, lambda: bool(dialog._auth_url))
    assert dialog._auth_url == "http://127.0.0.1:53682/auth?state=abc123"
    assert dialog.auth_url_edit.text() == dialog._auth_url
    assert opened == [dialog._auth_url]
    assert NOTICE.strip() in dialog.auth_output.toPlainText()
    assert "authorize url" in log_path().read_text(encoding="utf-8")
    dialog.close()
    qapp.processEvents()
    assert dialog._auth_job is None or not dialog._auth_job.running()


def test_sign_in_without_rclone_shows_error(qapp: QApplication, tmp_path: Path, monkeypatch):
    boxes: list[str] = []
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.critical",
        lambda _parent, title, text: boxes.append(f"{title}\n{text}"),
    )
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, None)
    dialog.show()
    qapp.processEvents()
    dialog._google_sign_in()
    qapp.processEvents()
    assert boxes
    assert "rclone" in boxes[0].lower()
    dialog.close()


def test_dialog_close_kills_authorize_child(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setattr("forgesync.gui.add_account.open_target", lambda _url: True)
    monkeypatch.setattr("forgesync.gui.add_account.QMessageBox.critical", lambda *args, **kwargs: None)
    binary = _fake_rclone(tmp_path / "rclone")
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, str(binary))
    dialog.show()
    qapp.processEvents()
    dialog._google_sign_in()
    _wait_until(qapp, lambda: dialog._auth_job is not None and dialog._auth_job.running())
    pid = int(dialog._auth_job.proc.processId())
    assert pid > 0
    assert Path(f"/proc/{pid}").exists()
    dialog.close()
    qapp.processEvents()
    _wait_until(qapp, lambda: not Path(f"/proc/{pid}").exists())
    assert not Path(f"/proc/{pid}").exists()
    assert dialog._auth_job is None or not dialog._auth_job.running()


def test_second_sign_in_replaces_authorize_child(qapp: QApplication, tmp_path: Path, monkeypatch):
    monkeypatch.setattr("forgesync.gui.add_account.open_target", lambda _url: True)
    monkeypatch.setattr("forgesync.gui.add_account.QMessageBox.critical", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    binary = _fake_rclone(tmp_path / "rclone")
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, str(binary))
    dialog.show()
    qapp.processEvents()
    dialog._google_sign_in()
    _wait_until(qapp, lambda: dialog._auth_job is not None and dialog._auth_job.running())
    first = int(dialog._auth_job.proc.processId())
    dialog._google_sign_in()
    _wait_until(
        qapp,
        lambda: dialog._auth_job is not None
        and dialog._auth_job.running()
        and int(dialog._auth_job.proc.processId()) not in {0, first},
    )
    second = int(dialog._auth_job.proc.processId())
    assert first != second
    _wait_until(qapp, lambda: not Path(f"/proc/{first}").exists())
    assert not Path(f"/proc/{first}").exists()
    assert Path(f"/proc/{second}").exists()
    dialog.close()
    qapp.processEvents()
    _wait_until(qapp, lambda: not Path(f"/proc/{second}").exists())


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
        dialog = AddAccountDialog(store, str(tmp_path / "rclone"))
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


def test_bind_error_stderr_is_shown(qapp: QApplication, tmp_path: Path, monkeypatch):
    boxes: list[str] = []
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.critical",
        lambda _parent, title, text: boxes.append(f"{title}\n{text}"),
    )
    monkeypatch.setattr(
        "forgesync.gui.add_account.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.No,
    )
    binary = tmp_path / "rclone"
    binary.write_text(
        "#!/bin/sh\n"
        "echo 'Failed to start auth webserver: listen tcp 127.0.0.1:53682: bind: address already in use' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)
    store = Store(tmp_path / "config")
    store.load()
    dialog = AddAccountDialog(store, str(binary))
    dialog.show()
    qapp.processEvents()
    dialog._google_sign_in()
    _wait_until(qapp, lambda: "address already in use" in dialog.auth_output.toPlainText() or bool(boxes))
    assert "address already in use" in dialog.auth_output.toPlainText()
    dialog.close()


def test_check_authorize_smoke_with_fake_binary(tmp_path: Path):
    module = _load_check_authorize()
    binary = _fake_rclone(tmp_path / "rclone")
    code, output = module.run_authorize(str(binary), timeout=3)
    assert extract_auth_url(output)
    assert code != 0 or extract_auth_url(output)
