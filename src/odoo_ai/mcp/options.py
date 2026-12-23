"""Command-line options of `odoo-ai-mcp`."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .errors import ToolError

USAGE = "usage: odoo-ai-mcp --session-dir <folder> [--runtime-dir <folder>] [--no-demo-data]"


@dataclass(frozen=True, slots=True)
class Options:
    session_dir: Path
    runtime_dir: Path | None = None
    """Local Odoo runtime folder; screenshots are enabled when set."""
    demo_data: bool = True
    """Load Odoo demo data into screenshot databases."""


def parse_args(args: Iterable[str]) -> Options:
    session_dir: Path | None = None
    runtime_dir: Path | None = None
    demo_data = True
    rest = iter(args)
    for flag in rest:
        match flag:
            case "--session-dir":
                session_dir = Path(_value(rest))
            case "--runtime-dir":
                runtime_dir = Path(_value(rest))
            case "--no-demo-data":
                demo_data = False
            case _:
                raise ToolError(f"unknown option {flag}\n{USAGE}")
    if session_dir is None:
        raise ToolError(USAGE)
    return Options(session_dir, runtime_dir, demo_data)


def _value(rest: Iterable[str]) -> str:
    value = next(iter(rest), None)
    if value is None:
        raise ToolError(USAGE)
    return value
