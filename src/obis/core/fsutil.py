"""File helpers."""

import os
import uuid
from pathlib import Path


def write_atomic(path: Path, contents: bytes | str) -> None:
    """Write via a temp file + rename so readers never see a half-written file."""
    data = contents.encode() if isinstance(contents, str) else contents
    tmp = path.with_name(f".{path.name}.{uuid.uuid4()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
