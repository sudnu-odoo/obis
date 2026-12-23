import json
from pathlib import Path

import pytest

from odoo_ai.core.antigravity import PromptTooLongError, args, write_mcp_config
from odoo_ai.core.assistant import SYSTEM_PROMPT, DiagramTools, TurnSpec
from odoo_ai.core.models import Effort


def spec(conversation: str | None = None, **changes) -> TurnSpec:
    base = TurnSpec(
        prompt="Add a field",
        session_id="s1",
        resume=conversation is not None,
        conversation_id=conversation,
        read_dirs=[Path("/src/odoo")],
    )
    for key, value in changes.items():
        setattr(base, key, value)
    return base


def value_after(a: list[str], flag: str) -> str | None:
    return a[a.index(flag) + 1] if flag in a else None


def test_first_turn_leads_with_our_instructions_and_starts_a_new_conversation():
    a = args(spec())
    assert a[0] == "-p"
    assert a[1].startswith(SYSTEM_PROMPT)
    assert a[1].endswith("Add a field")
    assert value_after(a, "--output-format") == "stream-json"
    assert "--conversation" not in a
    assert value_after(a, "--add-dir") == "/src/odoo"


def test_the_first_message_says_where_the_odoo_source_is():
    # agy gives access to --add-dir folders without telling the model about them.
    first = args(spec())[1]
    assert "/src/odoo" in first
    assert "grep" in first
    assert "No Odoo source" in args(spec(read_dirs=[]))[1]
    assert "/src/odoo" not in args(spec("c"))[1]


def test_each_source_folder_is_labelled_with_its_version_and_edition(tmp_path):
    community, enterprise = tmp_path / "src/odoo", tmp_path / "src/enterprise"
    (community / "odoo").mkdir(parents=True)
    enterprise.mkdir()
    (community / "odoo/release.py").write_text("version_info = (19, 0, 0, FINAL, 0, '')\n")
    first = args(spec(read_dirs=[community, enterprise]))[1]
    assert f"- Odoo 19.0 Community: {community}" in first
    assert f"- Odoo 19.0 Enterprise: {enterprise}" in first


def test_without_a_chosen_model_the_balanced_one_is_used():
    assert value_after(args(spec()), "--model") == "gemini-3.8-flash-medium"


def test_later_turns_resume_the_conversation_with_the_bare_message():
    a = args(spec("conv-1"))
    assert a[1] == "Add a field"
    assert value_after(a, "--conversation") == "conv-1"


def test_a_message_starting_with_a_dash_is_not_taken_for_a_flag():
    assert not args(spec("c", prompt="-1 day"))[1].startswith("-")


def test_a_prompt_too_long_for_one_argument_is_refused_with_a_reason():
    with pytest.raises(PromptTooLongError, match="too long for Antigravity"):
        args(spec("c", prompt="x" * 200 * 1024))
    assert args(spec("c", prompt="x" * 100 * 1024))


def test_model_is_passed_when_chosen():
    assert value_after(args(spec(model="claude-sonnet-4-6")), "--model") == "claude-sonnet-4-6"


def test_effort_is_passed_when_chosen():
    a = args(spec(model="claude-sonnet-4-6", effort=Effort.LOW))
    assert value_after(a, "--effort") == "low"


@pytest.mark.parametrize(
    "model", ["gemini-3.8-flash-low", "gemini-3.8-flash-high", "gpt-oss-120b-medium"]
)
def test_effort_is_left_out_for_models_whose_name_sets_it(model):
    # agy refuses "--model gemini-3.8-flash-low --effort medium".
    assert "--effort" not in args(spec(model=model, effort=Effort.MEDIUM))


def test_effort_is_kept_for_models_without_one():
    a = args(spec(model="claude-sonnet-4-6", effort=Effort.HIGH))
    assert value_after(a, "--effort") == "high"


def test_diagram_tools_are_preapproved_for_this_run_only():
    tools = DiagramTools(program=Path("/app/specs-mcp"), session_dir=Path("/s"))
    settings = json.loads(value_after(args(spec(diagram_tools=tools)), "--settings"))
    assert settings == {"permissions": {"allow": ["mcp(specs/*)"]}}


def test_mcp_config_is_written_where_agy_reads_it(tmp_path):
    write_mcp_config(tmp_path, DiagramTools(program=Path("/app/specs-mcp"), session_dir=tmp_path))
    config = json.loads((tmp_path / ".agents/mcp_config.json").read_text())
    assert config["mcpServers"]["specs"]["command"] == "/app/specs-mcp"
    assert config["mcpServers"]["specs"]["args"][0] == "--session-dir"
