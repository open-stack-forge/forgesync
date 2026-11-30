from __future__ import annotations

import threading
import time
from typing import Any

from PySide6.QtCore import QObject, QProcess, QThread, Signal

from forgesync.logparse import push_stream


class CapturedRun(QObject):
    """Run rclone once and return stdout and stderr separately."""

    chunk = Signal(str)
    done = Signal(int, str, str)

    def __init__(self, argv: list[str], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.argv = list(argv)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.proc.readyReadStandardOutput.connect(self._read_stdout)
        self.proc.readyReadStandardError.connect(self._read_stderr)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._failed)
        self._sent = False
        self._stdout = ""
        self._stderr = ""

    def running(self) -> bool:
        return self.proc.state() != QProcess.ProcessState.NotRunning

    def start(self) -> None:
        program, *args = self.argv
        self.proc.start(program, args)

    def stop(self, wait_ms: int = 5000) -> None:
        """Terminate the child and wait so it cannot keep a bound port."""

        for signal in (self.chunk, self.done):
            try:
                signal.disconnect()
            except RuntimeError:
                pass
        if not self.running():
            return
        self.proc.terminate()
        if not self.proc.waitForFinished(wait_ms):
            self.proc.kill()
            self.proc.waitForFinished(2000)

    def _emit_chunk(self, text: str) -> None:
        if text:
            self.chunk.emit(text)

    def _read_stdout(self) -> None:
        text = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self._stdout += text
        self._emit_chunk(text)

    def _read_stderr(self) -> None:
        text = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")
        self._stderr += text
        self._emit_chunk(text)

    def _finished(self, code: int, _status) -> None:
        self._read_stdout()
        self._read_stderr()
        if self._sent:
            return
        self._sent = True
        self.done.emit(int(code), self._stdout, self._stderr)

    def _failed(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart and not self._sent:
            self._sent = True
            self.done.emit(-1, self._stdout, self._stderr or "Could not start rclone")


def bisync_rpc_params(argv: list[str]) -> dict[str, Any]:
    """Map a ``rclone bisync`` argv onto rclone RC ``sync/bisync`` parameters."""

    params: dict[str, Any] = {
        "createEmptySrcDirs": True,
        "resilient": True,
        "recover": True,
        "_async": True,
        "_config": {"UseJSONLog": True, "Verbose": 1},
    }
    args = list(argv)
    if len(args) >= 2 and args[1] == "bisync":
        if len(args) >= 3:
            params["path1"] = args[2]
        if len(args) >= 4:
            params["path2"] = args[3]
        rest = args[4:]
    else:
        rest = args
    config = params["_config"]
    i = 0
    while i < len(rest):
        item = rest[i]
        if item == "--workdir" and i + 1 < len(rest):
            params["workdir"] = rest[i + 1]
            i += 2
            continue
        if item == "--filters-file" and i + 1 < len(rest):
            params["filtersFile"] = rest[i + 1]
            i += 2
            continue
        if item == "--bwlimit" and i + 1 < len(rest):
            config["BwLimit"] = rest[i + 1]
            i += 2
            continue
        if item == "--backup-dir1" and i + 1 < len(rest):
            params["backupDir1"] = rest[i + 1]
            i += 2
            continue
        if item == "--backup-dir2" and i + 1 < len(rest):
            params["backupDir2"] = rest[i + 1]
            i += 2
            continue
        if item == "--resync-mode" and i + 1 < len(rest):
            params["resync"] = True
            params["resyncMode"] = rest[i + 1]
            i += 2
            continue
        if item == "--conflict-resolve" and i + 1 < len(rest):
            params["conflictResolve"] = rest[i + 1]
            i += 2
            continue
        if item == "--conflict-loser" and i + 1 < len(rest):
            params["conflictLoser"] = rest[i + 1]
            i += 2
            continue
        if item == "--conflict-suffix" and i + 1 < len(rest):
            params["conflictSuffix"] = rest[i + 1]
            i += 2
            continue
        if item == "--drive-skip-gdocs":
            config["DriveSkipGdocs"] = True
            i += 1
            continue
        i += 1
    params["_config"] = config
    return params


class _BisyncThread(QThread):
    line = Signal(str)
    finished_code = Signal(int)

    def __init__(self, argv: list[str], stop_event: threading.Event, parent=None) -> None:
        super().__init__(parent)
        self.argv = list(argv)
        self.stop_event = stop_event
        self.jobid = None

    def run(self) -> None:
        try:
            from forgesync.rclone_lib import rpc

            params = bisync_rpc_params(self.argv)
            result = rpc("sync/bisync", params)
            jobid = result.get("jobid")
            self.jobid = jobid
            if jobid is None:
                self.line.emit("librclone sync/bisync finished")
                self.finished_code.emit(0)
                return
            self.line.emit(f"librclone job {jobid}")
            while not self.stop_event.is_set():
                status = rpc("job/status", {"jobid": jobid})
                if status.get("finished"):
                    if status.get("success"):
                        self.finished_code.emit(0)
                        return
                    self.line.emit(str(status.get("error") or status))
                    self.finished_code.emit(1)
                    return
                time.sleep(0.4)
            try:
                rpc("job/stop", {"jobid": jobid})
            except Exception as exc:
                self.line.emit(f"librclone job stop: {exc}")
            self.finished_code.emit(-1)
        except Exception as exc:
            self.line.emit(str(exc))
            self.finished_code.emit(1)


class ProcessRunner(QObject):
    """Long-running bisync. Prefer librclone RPC; fall back to the rclone binary."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._failed)
        self._buffer = ""
        self._on_line = None
        self._on_exit = None
        self._exit_sent = False
        self._rpc_thread: _BisyncThread | None = None
        self._rpc_stop = threading.Event()

    def running(self) -> bool:
        if self._rpc_thread is not None and self._rpc_thread.isRunning():
            return True
        return self.proc.state() != QProcess.ProcessState.NotRunning

    def start(self, argv: list[str], on_line, on_exit) -> None:
        self._on_line = on_line
        self._on_exit = on_exit
        self._buffer = ""
        self._exit_sent = False
        self._rpc_stop.clear()
        if self._use_librclone(argv):
            thread = _BisyncThread(argv, self._rpc_stop, self)
            thread.line.connect(self._rpc_line)
            thread.finished_code.connect(self._emit_exit)
            self._rpc_thread = thread
            thread.start()
            return
        program, *args = argv
        self.proc.start(program, args)

    def stop(self) -> None:
        self._rpc_stop.set()
        if self._rpc_thread is not None and self._rpc_thread.isRunning():
            self._rpc_thread.wait(2000)
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.terminate()

    def _use_librclone(self, argv: list[str]) -> bool:
        if len(argv) < 2 or argv[1] != "bisync":
            return False
        try:
            from forgesync.rclone_lib import available

            return available()
        except Exception:
            return False

    def _rpc_line(self, text: str) -> None:
        if self._on_line is not None and text:
            self._on_line(text)

    def _read(self) -> None:
        chunk = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self._buffer, lines = push_stream(self._buffer, chunk)
        for line in lines:
            if self._on_line is not None:
                self._on_line(line)

    def _emit_exit(self, code: int) -> None:
        if self._exit_sent:
            return
        if self._buffer.strip() and self._on_line is not None:
            self._on_line(self._buffer)
        self._buffer = ""
        callback = self._on_exit
        self._on_line = None
        self._on_exit = None
        self._exit_sent = True
        self._rpc_thread = None
        if callback is not None:
            callback(int(code))

    def _finished(self, code: int, _status) -> None:
        self._emit_exit(int(code))

    def _failed(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._emit_exit(-1)
