"""The consultant guides: short Markdown files the assistant reads only when a question
needs them. They ship inside the app and are written into each session's `guides/`
folder, so every assistant can read them and an app update refreshes them."""

from importlib import resources
from pathlib import Path

from obis.core.fsutil import write_atomic

DIR = "guides"

_NAMES = (
    "analysis.md",
    "impact-check.md",
    "odoo-online.md",
    "odoo-sh.md",
    "moving-to-sh.md",
    "upgrade-impact.md",
    "lessons.md",
    "spec-patterns.md",
    "odoo-howto.md",
    "version-comparison.md",
    "gap-analysis.md",
    "rfp-gap.md",
    "process-map.md",
    "dev-spec.md",
)


def _load() -> tuple[tuple[str, str], ...]:
    folder = resources.files("obis.core") / DIR
    return tuple((name, (folder / name).read_text(encoding="utf-8")) for name in _NAMES)


GUIDES: tuple[tuple[str, str], ...] = _load()
"""Every guide: its file name and its text."""


def install(session_dir: Path) -> None:
    """Write the guides into `session_dir/guides`, only those missing or changed."""
    folder = session_dir / DIR
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in GUIDES:
        path = folder / name
        try:
            current = path.read_text(encoding="utf-8")
        except OSError:
            current = None
        if current != text:
            write_atomic(path, text.encode())
