"""Keeps one index file per Odoo version, made again when its source changed."""

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from obis.mcp.errors import ToolError
from obis.mcp.graph import fingerprint
from obis.runtime.state import file_lock

from .files import source_files
from .index import Index

FORMAT = 4
"""Raised when what an index holds changes, so the ones already made are replaced."""


def ensure(folder: Path, roots: Sequence[Path]) -> Path:
    """The index of these source folders, kept in `folder`; made first when missing and
    again when the source moved on. Reading a version takes a while: a program of its own
    does it, so nothing else waits."""
    out, stamp = folder / "knowledge.db", folder / "knowledge.fingerprint"
    current = f"{FORMAT}\n{fingerprint(roots)}"
    if out.is_file() and _read(stamp) == current:
        return out
    with file_lock(folder / "knowledge.lock"):
        # Another chat, or the app itself, may just have made it.
        if not (out.is_file() and _read(stamp) == current):
            _make(out, roots)
            stamp.write_text(current, encoding="utf-8")
    return out


def _make(out: Path, roots: Sequence[Path]) -> None:
    done = subprocess.run(
        [sys.executable, "-m", __package__, str(out), *map(str, roots)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        lines = done.stderr.splitlines()
        raise ToolError(f"Could not read the Odoo source: {lines[-1] if lines else ''}")


def in_memory(folders: Sequence[Path]) -> Index:
    """An index of a client's own modules: few enough to read every time."""
    return Index.build(source_files(folders))


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
