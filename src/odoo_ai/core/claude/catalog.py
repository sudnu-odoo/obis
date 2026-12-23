"""The models the installed Claude Code offers, read from the CLI itself: `list_models`
over stream-json answers without an API turn."""

import json
import subprocess
from pathlib import Path
from typing import Any

from odoo_ai.core.models import Model
from odoo_ai.core.providers import Provider

_REQUEST = '{"type":"control_request","request_id":"models","request":{"subtype":"list_models"}}\n'
_TIMEOUT = 20


class CatalogError(Exception):
    """The CLI cannot be run, takes too long, or is too old to answer."""


def list_models(program: Path) -> list[Model]:
    """The CLI's own picker list: its main models, newer ones it cannot run yet first,
    then the others in its order."""
    command = [
        str(program),
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--strict-mcp-config",
    ]
    try:
        done = subprocess.run(
            command, input=_REQUEST, capture_output=True, text=True, timeout=_TIMEOUT, check=False
        )
    except subprocess.TimeoutExpired as e:
        raise CatalogError("Claude Code took too long to list its models") from e
    except OSError as e:
        raise CatalogError(f"running Claude Code: {e}") from e
    listed = parse(done.stdout)
    if listed is None:
        raise CatalogError("this Claude Code does not list its models")
    return listed


def _rows(line: str) -> list[dict[str, Any]] | None:
    try:
        v = json.loads(line)
        response = v["response"]
        if response["subtype"] != "success":
            return None
        rows = response["response"]["models"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(rows, list) or not all(
        isinstance(r, dict)
        and isinstance(r.get("value"), str)
        and isinstance(r.get("displayName"), str)
        for r in rows
    ):
        return None
    return rows


def parse(stdout: str) -> list[Model] | None:
    """The models in the CLI's answer to `list_models`; None when it did not answer.
    Older models it only shows under "more" and its "Default" row are left out."""
    rows = next((r for r in map(_rows, stdout.splitlines()) if r is not None), None)
    if rows is None:
        return None
    listed = [
        Model(
            id=row["value"],
            label=row["displayName"].removeprefix("Claude "),
            provider=Provider.CLAUDE.display_name,
            needs_update=row.get("disabled") is True,
        )
        for row in rows
        if row.get("overflow") is not True and row["value"] != "default"
    ]
    # Stable: the CLI's order is kept within each group.
    listed.sort(key=lambda m: not m.needs_update)
    return listed or None
