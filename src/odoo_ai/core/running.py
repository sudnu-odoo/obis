"""Which sessions are in use, by a chat turn or by a command changing them."""

import threading
from types import TracebackType


class Reservation:
    """Holds reserved sessions until released; use it as a context manager so a
    failing holder can never leave a session locked until restart."""

    def __init__(self, sessions: "RunningSessions", ids: list[str]) -> None:
        self._sessions = sessions
        self._ids = ids
        self._released = False

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._sessions._free(self._ids)

    def __enter__(self) -> "Reservation":
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.release()


class RunningSessions:
    """Session id -> what is using it: a chat turn (with its cancel switch) or a command
    deleting, moving or reconfiguring the session (no switch)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._uses: dict[str, threading.Event | None] = {}

    def reserve_turn(self, id: str) -> tuple[Reservation, threading.Event] | None:
        """The reservation and the signal `cancel` sets, or None when the session is in use."""
        cancel = threading.Event()
        reservation = self._insert([id], cancel)
        return None if reservation is None else (reservation, cancel)

    def reserve(self, ids: list[str]) -> Reservation | None:
        """All of `ids` at once, or none when one of them is in use."""
        return self._insert(ids, None)

    def _insert(self, ids: list[str], cancel: threading.Event | None) -> Reservation | None:
        with self._lock:
            if any(id in self._uses for id in ids):
                return None
            for id in ids:
                self._uses[id] = cancel
        return Reservation(self, list(ids))

    def _free(self, ids: list[str]) -> None:
        with self._lock:
            for id in ids:
                self._uses.pop(id, None)

    def turns(self) -> list[str]:
        """Sessions whose assistant is answering, sorted."""
        with self._lock:
            return sorted(id for id, cancel in self._uses.items() if cancel is not None)

    def cancel(self, id: str) -> None:
        """Ask the turn running in `id` to stop. Its entry stays until the turn has really
        ended, so a new turn cannot start while the old process shuts down."""
        with self._lock:
            cancel = self._uses.get(id)
        if cancel is not None:
            cancel.set()
