"""Events pushed to every open window, the replacement for Tauri's ``emit``.

``emit`` may be called from any thread: background work (downloads, AI turns)
runs in threads, while the windows listen on the server's event loop.
"""

import asyncio
import contextlib
from typing import Any

from obis.app.registry import to_json


class EventBus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._listeners: set[asyncio.Queue[dict[str, Any]]] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def emit(self, event: str, payload: Any = None) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        message = {"event": event, "payload": to_json(payload)}
        self._loop.call_soon_threadsafe(self._deliver, message)

    def _deliver(self, message: dict[str, Any]) -> None:
        for queue in self._listeners:
            queue.put_nowait(message)

    @contextlib.contextmanager
    def subscribe(self):  # type: ignore[no-untyped-def]
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._listeners.add(queue)
        try:
            yield queue
        finally:
            self._listeners.discard(queue)
