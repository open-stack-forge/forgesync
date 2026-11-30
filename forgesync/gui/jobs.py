from __future__ import annotations

from PySide6.QtCore import QObject, QProcess, Signal

from forgesync.logparse import push_stream


class CapturedRun(QObject):
    """Run rclone once and return stdout and stderr separately.

    ``chunk`` fires as bytes arrive so long-running commands such as
    ``rclone authorize`` can surface a sign-in URL before the process exits.
    """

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
        """Terminate the child and wait so it cannot keep port 53682."""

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


class ProcessRunner(QObject):
    """Long-running bisync process. Logs from both streams are merged."""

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

    def running(self) -> bool:
        return self.proc.state() != QProcess.ProcessState.NotRunning

    def start(self, argv: list[str], on_line, on_exit) -> None:
        self._on_line = on_line
        self._on_exit = on_exit
        self._buffer = ""
        self._exit_sent = False
        program, *args = argv
        self.proc.start(program, args)

    def stop(self) -> None:
        if self.running():
            self.proc.terminate()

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
        if callback is not None:
            callback(code)

    def _finished(self, code: int, _status) -> None:
        self._emit_exit(int(code))

    def _failed(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._emit_exit(-1)
