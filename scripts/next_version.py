#!/usr/bin/env python3
"""Sets the next version from the commits since the last release, and prints it.

[ADD] raises the minor number; [FIX], [IMP], [REF], [PERF] and [REM] the patch number.
Other commits release nothing, and nothing is printed. A major version is chosen by
hand: set it and push its tag."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MINOR = {"ADD"}
PATCH = {"FIX", "IMP", "REF", "PERF", "REM"}
# Each file, and how many of its first version numbers are the app's own.
VERSION_FILES = {
    "pyproject.toml": 1,
    "ui/package.json": 1,
    "ui/package-lock.json": 2,
}


def next_version(current: str, subjects: list[str]) -> str | None:
    tags = {found[1] for subject in subjects if (found := re.match(r"\[([A-Z]+)\]", subject))}
    major, minor, patch = map(int, current.split("."))
    if tags & MINOR:
        return f"{major}.{minor + 1}.0"
    if tags & PATCH:
        return f"{major}.{minor}.{patch + 1}"
    return None


def write_version(root: Path, current: str, new: str) -> None:
    written = re.compile(rf'(\bversion"?\s*[:=]\s*"){re.escape(current)}(")')
    for name, count in VERSION_FILES.items():
        path = root / name
        text, found = written.subn(rf"\g<1>{new}\g<2>", path.read_text(), count=count)
        if found != count:
            raise SystemExit(f"{name} does not hold version {current}")
        path.write_text(text)


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def main() -> None:
    last = _git("describe", "--tags", "--match", "v*", "--abbrev=0")
    current = last.removeprefix("v")
    subjects = _git("log", "--format=%s", f"{last}..HEAD").splitlines()
    new = next_version(current, subjects)
    if new is None:
        return
    write_version(ROOT, current, new)
    print(new)


if __name__ == "__main__":
    main()
