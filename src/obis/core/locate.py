"""Finds AI CLI executables. Apps launched from the desktop menu often lack
`~/.local/bin` and nvm folders on PATH, so common install places are searched too."""

import os
from pathlib import Path

from obis import paths


def locate(name: str) -> Path | None:
    """The executable `name` on this machine: on `PATH`, then in the usual per-user
    install folders."""
    folders = user_bin_dirs(Path.home())
    if name == "codex":
        folders += paths.codex_install_dirs(Path.home())
    return find_executable(name, os.environ.get("PATH"), folders)


def find_executable(name: str, path_var: str | None, extra_dirs: list[Path]) -> Path | None:
    """First executable named `name` in the `PATH`-style list, then in `extra_dirs`."""
    from_path = [Path(d) for d in path_var.split(os.pathsep)] if path_var else []
    for folder in [*from_path, *extra_dirs]:
        candidate = folder / name
        if _is_executable(candidate):
            return candidate
    return None


def user_bin_dirs(home: Path) -> list[Path]:
    """`~/.local/bin`, `~/.claude/local`, `~/.npm-global/bin` and every nvm Node
    version's `bin`, newest version first."""
    nvm = home / ".nvm/versions/node"
    versions: list[tuple[list[int], Path]] = []
    if nvm.is_dir():
        for entry in nvm.iterdir():
            parts = entry.name.removeprefix("v").split(".")
            if all(p.isdigit() for p in parts):
                versions.append(([int(p) for p in parts], entry / "bin"))
    versions.sort(key=lambda v: v[0], reverse=True)
    return [
        home / ".local/bin",
        home / ".claude/local",
        home / ".npm-global/bin",
        *(folder for _, folder in versions),
    ]


def _is_executable(path: Path) -> bool:
    try:
        return path.is_file() and bool(path.stat().st_mode & 0o111)
    except OSError:
        return False
