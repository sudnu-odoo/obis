from pathlib import Path

from odoo_ai.core.locate import find_executable, user_bin_dirs


def make(path: Path, executable: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755 if executable else 0o644)


def test_path_wins_over_extra_dirs(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    make(a / "claude", True)
    make(b / "claude", True)
    assert find_executable("claude", f"/nonexistent:{a}", [b]) == a / "claude"


def test_falls_back_to_extra_dirs_and_skips_non_executables(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    make(a / "claude", False)
    make(b / "claude", True)
    assert find_executable("claude", str(a), [b]) == b / "claude"
    assert find_executable("no-such-tool", None, [a, b]) is None


def test_user_bin_dirs_lists_nvm_versions_newest_first(tmp_path: Path):
    nvm = tmp_path / ".nvm/versions/node"
    for version in ["v18.20.0", "v20.20.2", "v20.9.0"]:
        (nvm / version / "bin").mkdir(parents=True)
    assert user_bin_dirs(tmp_path) == [
        tmp_path / ".local/bin",
        tmp_path / ".claude/local",
        tmp_path / ".npm-global/bin",
        nvm / "v20.20.2/bin",
        nvm / "v20.9.0/bin",
        nvm / "v18.20.0/bin",
    ]
