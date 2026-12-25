"""Runs one chat turn of an AI CLI as a child process and streams its events."""

import contextlib
import os
import signal
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from obis.core.assistant import LineParser
from obis.core.events import ChatEvent, Finished

_STDERR_TAIL = 600
_CANCEL_POLL = 0.05


@dataclass(frozen=True)
class CliTurn:
    """One invocation of a provider CLI."""

    program: Path
    args: list[str]
    cwd: Path
    prompt: str
    """Sent on stdin, then stdin is closed."""
    env: dict[str, str] | None = None


def run_turn(
    turn: CliTurn,
    parse: LineParser,
    on_event: Callable[[ChatEvent], None],
    cancel: threading.Event,
) -> None:
    """Run the turn, sending every parsed event to `on_event`. Blocks until it ends.

    Always ends with exactly one `Finished`, also when the CLI is missing, crashes,
    exits without a result, or `cancel` is set (the process group is killed)."""
    try:
        process = _spawn(turn)
    except OSError as e:
        on_event(_failure(f"{turn.program} could not be started: {e}"))
        return
    _write_and_close(process, turn.prompt)
    stderr = _Collector(process)
    watcher = _CancelWatcher(process, cancel)

    finished = _stream(process, parse, on_event)
    status = process.wait()
    watcher.stop()
    # Helpers the CLI started (e.g. MCP servers) must not outlive the turn.
    _kill_group(process.pid)
    if finished:
        return
    if watcher.fired:
        on_event(_failure("Stopped."))
        return
    on_event(_failure(_exit_message(status, stderr.text())))


def _spawn(turn: CliTurn) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [str(turn.program), *turn.args],
        cwd=turn.cwd,
        env=turn.env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        # Own process group, so cancelling also stops everything the CLI spawned.
        start_new_session=True,
    )


def _stream(
    process: subprocess.Popen[bytes], parse: LineParser, on_event: Callable[[ChatEvent], None]
) -> bool:
    """Forward events until the output ends; whether a `Finished` was among them.
    Anything after the first `Finished` is dropped."""
    assert process.stdout is not None
    finished = False
    for raw in process.stdout:
        if finished:
            continue
        for event in parse(raw.decode("utf-8", errors="replace").rstrip("\r\n")):
            on_event(event)
            if isinstance(event, Finished):
                finished = True
                break
    return finished


def _write_and_close(process: subprocess.Popen[bytes], prompt: str) -> None:
    """Closing stdin after the write tells the CLI the prompt is complete."""

    def write() -> None:
        assert process.stdin is not None
        try:
            process.stdin.write(prompt.encode())
            process.stdin.close()
        except OSError:
            pass

    threading.Thread(target=write, daemon=True).start()


class _Collector:
    """Reads stderr on its own thread, so a chatty CLI never blocks on a full pipe."""

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        self._data = b""
        self._stream = process.stderr
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        assert self._stream is not None
        self._data = self._stream.read()

    def text(self) -> str:
        self._thread.join(timeout=1)
        return self._data.decode("utf-8", errors="replace")


class _CancelWatcher:
    def __init__(self, process: subprocess.Popen[bytes], cancel: threading.Event) -> None:
        self.fired = False
        self._process = process
        self._cancel = cancel
        self._done = threading.Event()
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        while not self._done.is_set():
            if self._cancel.wait(_CANCEL_POLL):
                self.fired = True
                _kill_group(self._process.pid)
                return

    def stop(self) -> None:
        self._done.set()


def _kill_group(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def _exit_message(status: int, stderr: str) -> str:
    stderr = stderr.strip()
    if stderr:
        return stderr[-_STDERR_TAIL:]
    if status == 0:
        return "The assistant ended unexpectedly without an answer."
    if status > 0:
        return f"The assistant ended unexpectedly (exit code {status})."
    return f"The assistant ended unexpectedly (signal {-status})."


def _failure(message: str) -> Finished:
    return Finished(is_error=True, message=message)
