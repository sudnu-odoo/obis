import json

import pytest

from obis.core.assistant import SYSTEM_PROMPT, DiagramTools, TurnSpec
from obis.core.claude import ALLOWED_TOOLS, args
from obis.core.guides import GUIDES
from obis.core.models import Effort


def spec(resume: bool = False, **changes) -> TurnSpec:
    base = TurnSpec(
        prompt="Add a field",
        session_id="abc",
        resume=resume,
        read_dirs=["/src/odoo", "/src/enterprise"],
    )
    for key, value in changes.items():
        setattr(base, key, value)
    return base


def value_after(a: list[str], flag: str) -> str | None:
    return a[a.index(flag) + 1] if flag in a else None


def tools(session_dir: str, runtime_dir: str | None = None, demo_data: bool = True):
    return DiagramTools(
        program="/app/specs-mcp",
        session_dir=session_dir,
        runtime_dir=runtime_dir,
        demo_data=demo_data,
    )


def test_effort_is_passed_only_when_chosen():
    assert "--effort" not in args(spec())
    assert value_after(args(spec(effort=Effort.HIGH)), "--effort") == "high"


def test_diagram_tools_are_offered_and_preapproved_for_the_session():
    a = args(spec(diagram_tools=tools("/home/u/Obis/Acme/abc")))
    assert json.loads(value_after(a, "--mcp-config")) == {
        "mcpServers": {
            "specs": {
                "command": "/app/specs-mcp",
                "args": ["--session-dir", "/home/u/Obis/Acme/abc"],
            }
        }
    }
    assert value_after(a, "--allowedTools") == "Read,Grep,Glob,mcp__specs"
    assert value_after(a, "--tools") == ALLOWED_TOOLS


def test_the_runtime_is_passed_on_for_screenshots():
    a = args(spec(diagram_tools=tools("/s", "/home/u/.local/share/obis/runtime")))
    config = json.loads(value_after(a, "--mcp-config"))
    assert config["mcpServers"]["specs"]["args"] == [
        "--session-dir",
        "/s",
        "--runtime-dir",
        "/home/u/.local/share/obis/runtime",
    ]


def test_screenshots_cannot_be_opened_as_pictures():
    assert value_after(args(spec()), "--disallowedTools") == (
        "Read(./screenshots/**),mcp__specs__odoo_screenshots"
    )


@pytest.mark.parametrize(
    "rule",
    [
        "Every element that changes or matters is outlined, with an arrow to its own note",
        "Never abstract flow charts",
        "a storyboard, one screenshot per state",
        "AS-IS section first",
        "odoo_where_used",
        "stacked top to bottom",
        "Colours carry no meaning",
        "One document creating another",
        "Never ask for, read or reproduce customer data",
        "Test cases",
        "go in your chat answer, not in the drawing",
        "guides/spec-patterns.md",
        "[NEW] Approver (x_approver), many2one to res.users",
        "never method, report, group or setting names",
        "never how it is built",
        "never code",
        "Reply in the language of the user's latest message",
        "never a tab: the tab holding the fields your notes point at",
        "call odoo_views once with every model the spec shows",
        "never at a name from memory",
        "or `tab` (a new tab it goes in",
        "it is shown for the screenshot",
        "Build the whole spec with one spec_build call",
        "prototype",
        "send the whole corrected plan to spec_build again",
        "The user does not run tools",
        "Check what is possible first",
        "Look for the Odoo way first",
        "If everything can be done: do not report a check",
        "talk it through in the chat like a colleague would",
        "Do not mention Studio and never use `x_studio_` names",
        "never take them as facts",
        "Never suggest moving the client to another hosting",
        "## Guides",
        "No code in the chat",
        "no section or remark addressed to developers",
        "never give prices",
    ],
)
def test_the_spec_rules_are_kept(rule):
    assert rule in SYSTEM_PROMPT + dict(GUIDES)["dev-spec.md"]


def test_no_demo_data_is_passed_to_the_tools():
    a = args(spec(diagram_tools=tools("/s", "/rt", demo_data=False)))
    assert json.loads(value_after(a, "--mcp-config"))["mcpServers"]["specs"]["args"] == [
        "--session-dir",
        "/s",
        "--runtime-dir",
        "/rt",
        "--no-demo-data",
    ]


def test_without_diagram_tools_no_mcp_server_is_configured():
    a = args(spec())
    assert value_after(a, "--mcp-config") is None
    assert value_after(a, "--allowedTools") == ALLOWED_TOOLS


def test_headless_streaming_output():
    a = args(spec())
    assert a[0] == "-p"
    assert value_after(a, "--output-format") == "stream-json"
    assert "--verbose" in a
    assert "--include-partial-messages" in a


def test_locked_down_to_read_only_tools_and_no_user_settings():
    a = args(spec())
    assert value_after(a, "--tools") == ALLOWED_TOOLS
    assert value_after(a, "--allowedTools") == ALLOWED_TOOLS
    assert value_after(a, "--setting-sources") == "project"
    assert "--strict-mcp-config" in a
    assert value_after(a, "--append-system-prompt") == SYSTEM_PROMPT


def test_first_turn_sets_session_id_later_turns_resume():
    first = args(spec())
    assert value_after(first, "--session-id") == "abc"
    assert "--resume" not in first
    later = args(spec(resume=True))
    assert value_after(later, "--resume") == "abc"
    assert "--session-id" not in later


def test_only_the_files_given_may_be_changed():
    s = spec(write_files=["/p/.context/memory.md"])
    assert value_after(args(s), "--allowedTools") == "Read,Grep,Glob,Edit(//p/.context/memory.md)"
    assert value_after(args(s), "--tools") == "Read,Grep,Glob,Edit,Write"
    assert value_after(args(spec()), "--tools") == ALLOWED_TOOLS


def test_each_read_dir_is_added():
    a = args(spec())
    dirs = [a[i + 1] for i, x in enumerate(a) if x == "--add-dir"]
    assert dirs == ["/src/odoo", "/src/enterprise"]


def test_model_only_when_chosen():
    assert value_after(args(spec()), "--model") is None
    assert value_after(args(spec(model="sonnet")), "--model") == "sonnet"
