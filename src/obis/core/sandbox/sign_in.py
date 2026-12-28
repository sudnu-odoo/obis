"""Claude's sign-in for one sandboxed turn.

The sandbox gets a copy, and a renewed one is saved back. Sharing the file itself
would not do: a program cannot replace a file mounted on its own, and a renewal that
is not saved signs the person out."""

import contextlib
import json
from collections.abc import Iterator
from pathlib import Path

from obis.core.fsutil import write_atomic


@contextlib.contextmanager
def lent(real: Path, copy: Path) -> Iterator[None]:
    """Put a copy of the sign-in at `copy`, and bring it back to `real` if it changed."""
    before = _read(real)
    if before is None:
        yield
        return
    copy.touch(mode=0o600)
    copy.write_bytes(before)
    try:
        yield
    finally:
        after = _read(copy)
        # A renewal made outside during the turn is the newer one: it stays.
        if after != before and _is_sign_in(after) and _read(real) == before:
            write_atomic(real, after)
            real.chmod(0o600)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _is_sign_in(content: bytes | None) -> bool:
    try:
        return "claudeAiOauth" in json.loads(content or b"")
    except (ValueError, TypeError):
        return False
