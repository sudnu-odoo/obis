"""The installed CLI's tab-separated picker, rather than stale model names."""

import subprocess
from pathlib import Path

from obis.core.models import Effort, Model


def parse(text: str) -> list[Model] | None:
    listed: list[Model] = []
    for line in text.splitlines():
        id, separator, label = line.strip().partition("\t")
        if not separator or not id or not label:
            continue
        effort = Effort.parse_lenient(id.rsplit("-", 1)[-1])
        listed.append(Model(id=id, label=label, provider="Antigravity", effort=effort))
    return listed or None


def list_models(program: Path) -> list[Model] | None:
    try:
        done = subprocess.run(
            [str(program), "models"],
            cwd=program.parent,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse(done.stdout) if done.returncode == 0 else None
