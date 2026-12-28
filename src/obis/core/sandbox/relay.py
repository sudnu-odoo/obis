"""Runs the tools server outside the sandbox, reachable through one socket inside it.

The tools need Docker and Obis's own data, which the assistant must not reach."""

import contextlib
import os
import signal
import socket
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path


@contextlib.contextmanager
def serving(command: list[str], socket_path: Path) -> Iterator[None]:
    """Every connection to `socket_path` gets its own `command`, speaking on it.
    The servers are stopped on exit."""
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(socket_path))
    listener.listen()
    servers: list[subprocess.Popen[bytes]] = []

    def accept() -> None:
        while True:
            try:
                link, _ = listener.accept()
            except OSError:
                return
            with link, contextlib.suppress(OSError):
                servers.append(
                    subprocess.Popen(
                        command,
                        stdin=link,
                        stdout=link,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                )

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield
    finally:
        # Shutting down wakes the blocked accept; closing alone does not.
        listener.shutdown(socket.SHUT_RDWR)
        thread.join()
        listener.close()
        for server in servers:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(server.pid, signal.SIGKILL)
            server.wait()
