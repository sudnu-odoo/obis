from pathlib import Path

import pytest

from odoo_ai.mcp.errors import ToolError
from odoo_ai.mcp.options import Options, parse_args


def test_session_dir_alone() -> None:
    assert parse_args(["--session-dir", "/s"]) == Options(Path("/s"), None, True)


def test_all_options_in_any_order() -> None:
    args = ["--no-demo-data", "--runtime-dir", "/rt", "--session-dir", "/s"]
    assert parse_args(args) == Options(Path("/s"), Path("/rt"), False)


@pytest.mark.parametrize(
    "args",
    [[], ["--session-dir"], ["--session-dir", "/s", "--odev", "/x"]],
    ids=["session dir is required", "missing value", "unknown option"],
)
def test_mistakes_are_refused(args: list[str]) -> None:
    with pytest.raises(ToolError):
        parse_args(args)
