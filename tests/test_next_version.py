"""The version a push to main releases."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def load():
    spec = importlib.util.spec_from_file_location("next_version", ROOT / "scripts/next_version.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load()


@pytest.mark.parametrize(
    ("subjects", "expected"),
    [
        (["[FIX] sandbox: sign in"], "0.2.2"),
        (["[IMP] chat: faster", "[REF] core: tidy"], "0.2.2"),
        (["[FIX] one", "[ADD] browser: comment on a button"], "0.3.0"),
        (["Release 0.2.1", "Show the icon", "[DOC] readme"], None),
        ([], None),
    ],
)
def test_the_commits_choose_the_version(subjects, expected):
    assert release.next_version("0.2.1", subjects) == expected


def test_every_version_file_gets_the_new_number(tmp_path):
    (tmp_path / "ui").mkdir()
    for name in release.VERSION_FILES:
        (tmp_path / name).write_text((ROOT / name).read_text())
    current = (ROOT / "pyproject.toml").read_text().split('version = "')[1].split('"')[0]

    release.write_version(tmp_path, current, "9.9.9")

    for name, count in release.VERSION_FILES.items():
        assert (tmp_path / name).read_text().count('"9.9.9"') == count
