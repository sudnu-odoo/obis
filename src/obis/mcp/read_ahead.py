"""The files made from an Odoo version's source (its index and its graph): made ahead of
the first question about it, beside the source, and again when the source changes."""

from pathlib import Path
from typing import TYPE_CHECKING

from . import graph, knowledge
from .errors import ToolError

if TYPE_CHECKING:
    from obis.runtime.runtime import Runtime


def source_of(runtime: "Runtime", version: str) -> list[Path]:
    roots = runtime.source_dirs_for(version)
    if not roots:
        here = ", ".join(runtime.ready_versions()) or "none"
        raise ToolError(
            f"The source of Odoo {version} is not on this computer. Versions here: {here}. "
            "The person can add others in Settings, Odoo versions."
        )
    return roots


def knowledge_file(runtime: "Runtime", version: str) -> Path:
    return knowledge.ensure(_reading_folder(runtime, version), source_of(runtime, version))


def graph_file(runtime: "Runtime", version: str) -> Path:
    return graph.ensure(_reading_folder(runtime, version), source_of(runtime, version))


def read_ahead(runtime: "Runtime", version: str) -> None:
    """Quick when nothing changed since the last time."""
    knowledge_file(runtime, version)
    graph_file(runtime, version)


def _reading_folder(runtime: "Runtime", version: str) -> Path:
    """Beside the source, never in it: it can be a developer's own checkout."""
    return runtime.source_dir(version).parent
