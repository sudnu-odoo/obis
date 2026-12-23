"""Files shared by every process using one runtime folder (the app, the AI's tools):
locks, and JSON files changed under a lock."""

from __future__ import annotations

import contextlib
import fcntl
import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from odoo_ai.runtime.errors import OdooError


@contextlib.contextmanager
def file_lock(path: Path) -> Iterator[None]:
    """An exclusive lock shared between processes, held for the `with` block."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def read_json(path: Path) -> Any:
    """The file's value; `None` when it does not exist, an error when it is damaged."""
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise OdooError(f"{path} is damaged") from error


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, indent=2))
    temporary.replace(path)


def edit_json[T](path: Path, lock: Path, change: Callable[[dict[str, Any]], T]) -> T:
    """Read-modify-write under `lock`. Keep `change` quick: other processes wait."""
    with file_lock(lock):
        value = read_json(path) or {}
        result = change(value)
        write_json(path, value)
        return result


def now_ms() -> int:
    return int(time.time() * 1000)


def tail(text: str, size: int = 1500) -> str:
    return text.strip()[-size:]
