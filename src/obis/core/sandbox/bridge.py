"""The sandbox's two ways out, seen from inside:

    bridge.py tools SOCKET          joins stdin and stdout to the tools server
    bridge.py net SOCKET PROGRAM…   runs PROGRAM with SOCKET as its only network

Runs with the system's Python, so it imports nothing of Obis."""

import os
import socket
import subprocess
import sys
import threading


def main() -> None:
    mode, path, *program = sys.argv[1:]
    if mode == "tools":
        link = _connect(path)
        threading.Thread(target=forward, args=(sys.stdin.fileno(), link), daemon=True).start()
        forward(link.fileno(), sys.stdout.fileno())
    else:
        sys.exit(_run_behind_proxy(path, program))


def _run_behind_proxy(path: str, program: list[str]) -> int:
    listener = socket.create_server(("127.0.0.1", 0))

    def accept() -> None:
        while True:
            client, _ = listener.accept()
            gateway = _connect(path)
            for source, target in ((client, gateway), (gateway, client)):
                threading.Thread(target=forward, args=(source, target), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
    return subprocess.call(program, env={**os.environ, "HTTPS_PROXY": proxy, "HTTP_PROXY": proxy})


def _connect(path: str) -> socket.socket:
    link = socket.socket(socket.AF_UNIX)
    link.connect(path)
    return link


def forward(source: "socket.socket | int", target: "socket.socket | int") -> None:
    """Copy until `source` ends, then tell `target` nothing more is coming."""
    read = source.recv if isinstance(source, socket.socket) else lambda n: os.read(source, n)
    try:
        while data := read(65536):
            if isinstance(target, socket.socket):
                target.sendall(data)
            else:
                while data:
                    data = data[os.write(target, data) :]
        if isinstance(target, socket.socket):
            target.shutdown(socket.SHUT_WR)
    except OSError:
        pass


if __name__ == "__main__":
    main()
