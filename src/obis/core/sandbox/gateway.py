"""The only way from the sandbox to the network: an HTTPS proxy to the AI service."""

import contextlib
import socket
import threading
from collections.abc import Iterator
from pathlib import Path

from obis.core.sandbox.bridge import forward

_HEADER_LIMIT = 16 * 1024


@contextlib.contextmanager
def serving(socket_path: Path, domains: tuple[str, ...]) -> Iterator[None]:
    """Answer `CONNECT` on `socket_path` for `domains` and their subdomains, port 443."""
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(socket_path))
    listener.listen()

    def accept() -> None:
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=_serve, args=(client, domains), daemon=True).start()

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield
    finally:
        listener.shutdown(socket.SHUT_RDWR)
        thread.join()
        listener.close()


def allowed(host: str, port: str, domains: tuple[str, ...]) -> bool:
    return port == "443" and any(host == d or host.endswith(f".{d}") for d in domains)


def _serve(client: socket.socket, domains: tuple[str, ...]) -> None:
    with client, contextlib.suppress(OSError):
        header = b""
        while b"\r\n\r\n" not in header and len(header) < _HEADER_LIMIT:
            if not (data := client.recv(4096)):
                return
            header += data
        words = header.split(b"\r\n", 1)[0].decode("ascii", "replace").split()
        host, _, port = words[1].rpartition(":") if len(words) > 1 else ("", "", "")
        if words[:1] != ["CONNECT"] or not allowed(host, port, domains):
            client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            return
        with socket.create_connection((host, int(port)), timeout=30) as server:
            server.settimeout(None)
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            back = threading.Thread(target=forward, args=(server, client), daemon=True)
            back.start()
            forward(client, server)
            back.join()
