"""The files of a source tree that say how Odoo works, module by module."""

import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

_SKIPPED_FOLDERS = frozenset(
    {"tests", "demo", "i18n", "node_modules", "lib", "description", "upgrades", "migrations"}
)
_SKIPPED_MODULES = ("l10n_", "test_")
"""Country packages and Odoo's own test modules drown the answers in near-copies."""
_KINDS = (".py", ".xml", ".js")


@dataclass(frozen=True, slots=True)
class SourceFile:
    module: str
    path: Path
    shown: str
    """The path as an answer names it, from the version's folder."""

    @property
    def is_front_end(self) -> bool:
        return "/static/" in self.path.as_posix()

    def text(self) -> str:
        try:
            return self.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""


def source_files(roots: Sequence[Path]) -> Iterator[SourceFile]:
    for root in roots:
        for module, folder in _modules(root):
            yield from _files(module, folder, root)


def _modules(root: Path) -> Iterator[tuple[str, Path]]:
    for base, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if f[0] != "." and f not in _SKIPPED_FOLDERS)
        if "__manifest__.py" in files:
            folders.clear()
            if not Path(base).name.startswith(_SKIPPED_MODULES):
                yield Path(base).name, Path(base)


def _files(module: str, folder: Path, root: Path) -> Iterator[SourceFile]:
    for base, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if f[0] != "." and f not in _SKIPPED_FOLDERS)
        in_static = "/static" in f"{base[len(str(folder)) :]}/"
        if in_static and "/static/src" not in f"{base}/src":
            continue
        for name in sorted(files):
            if name == "__manifest__.py" or not name.endswith(_KINDS):
                continue
            if "demo" in name or (name.endswith(".js") and not in_static):
                continue
            path = Path(base) / name
            yield SourceFile(module, path, f"{root.name}/{path.relative_to(root).as_posix()}")
