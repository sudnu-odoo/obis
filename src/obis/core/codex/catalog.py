"""Visible models and their supported effort levels from the installed Codex."""

import json
import subprocess
from pathlib import Path
from typing import Any

from obis import paths
from obis.core.codex import state
from obis.core.models import Effort, Model

DEFAULT_MODEL = "gpt-6.2-sol"


def parse(text: str) -> list[Model] | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    rows = value.get("models") if isinstance(value, dict) else None
    if not isinstance(rows, list):
        return None
    listed: dict[str, Model] = {}
    for row in rows:
        model = _model(row)
        if model is not None:
            listed[model.id] = model
    return sorted(listed.values(), key=lambda m: m.id != DEFAULT_MODEL) or None


def _model(row: Any) -> Model | None:
    if not isinstance(row, dict) or row.get("visibility") != "list":
        return None
    id = row.get("slug")
    if not isinstance(id, str) or not id:
        return None
    levels = row.get("supported_reasoning_levels", [])
    efforts = (
        [
            effort
            for level in levels
            if isinstance(level, dict)
            if (effort := Effort.parse_lenient(str(level.get("effort")))) is not None
        ]
        if isinstance(levels, list)
        else []
    )
    label = row.get("display_name")
    return Model(
        id=id,
        label=label if isinstance(label, str) else id,
        provider="Codex",
        supported_efforts=efforts,
    )


def list_models(program: Path) -> list[Model] | None:
    try:
        home = state.service_home("catalog")
        done = subprocess.run(
            [str(program), "debug", "models"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
            check=False,
            env=state.environment(home),
            cwd=home,
        )
        listed = parse(done.stdout) if done.returncode == 0 else None
        if listed is not None:
            return listed
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        return parse(paths.codex_models_cache().read_text("utf-8"))
    except OSError:
        return None
