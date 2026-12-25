"""Codex contracts against recorded CLI output, without a network call."""

import json
import tomllib
from pathlib import Path

import pytest

from obis.core.assistant import DiagramTools, TurnSpec
from obis.core.codex import CodexAdapter
from obis.core.codex import usage as codex_usage
from obis.core.codex.catalog import parse
from obis.core.codex.parse import Parser
from obis.core.events import Conversation, Finished, TextDelta, ToolFinished, ToolStarted, Usage
from obis.core.models import Effort, default_model, provider_of
from obis.core.providers import Provider
from obis.mcp.memory import MemoryText, ProjectMemory

FIXTURES = Path(__file__).parents[1] / "fixtures/codex"


def test_catalog_keeps_every_visible_model_and_only_supported_efforts():
    models = parse((FIXTURES / "models.json").read_text())
    assert models
    assert models[0].id == default_model(Provider.CODEX) == "gpt-6.2-sol"
    assert len(models) == 9
    assert all(m.supported_efforts == list(Effort) for m in models)
    assert all(provider_of(m.id) is Provider.CODEX for m in models)
    assert parse('{"models":null}') is None
    assert parse("[]") is None


def test_recorded_answer_and_shell_turns():
    for name, text in (("answer", "ready"), ("shell", "Obis")):
        parser = Parser()
        events = [
            event
            for line in (FIXTURES / f"{name}.jsonl").read_text().splitlines()
            for event in parser(line)
        ]
        assert isinstance(events[0], Conversation)
        assert isinstance(events[-2], Usage)
        assert events[-1] == Finished(is_error=False)
        assert text in "".join(e.text for e in events if isinstance(e, TextDelta))
        if name == "shell":
            assert len([e for e in events if isinstance(e, ToolStarted)]) == 1
            assert ToolFinished(id="item_3", is_error=False) in events


def test_snapshots_do_not_repeat_text_or_expose_reasoning():
    parser = Parser()

    def item(kind, type, text):
        return parser(json.dumps({"type": kind, "item": {"id": "a", "type": type, "text": text}}))

    assert item("item.updated", "agent_message", "Hello") == [TextDelta(text="Hello")]
    assert item("item.completed", "agent_message", "Hello there") == [TextDelta(text=" there")]
    assert item("item.completed", "reasoning", "private") == []
    assert (
        parser(
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "id": "hidden",
                        "type": "agent_message",
                        "phase": "analysis",
                        "text": "private",
                    },
                }
            )
        )
        == []
    )
    assert parser("null") == parser("not json") == []


def test_failures_and_mcp_steps():
    parser = Parser()
    assert parser('{"type":"turn.failed","error":{"message":"Model unavailable"}}') == [
        Finished(is_error=True, message="Model unavailable")
    ]
    events = parser(
        json.dumps(
            {
                "type": "item.completed",
                "item": {
                    "id": "tool",
                    "type": "mcp_tool_call",
                    "server": "specs",
                    "tool": "spec_build",
                    "arguments": {"title": "A"},
                    "status": "failed",
                    "error": {"message": "bad"},
                },
            }
        )
    )
    assert events == [
        ToolStarted(id="tool", name="mcp__specs__spec_build", input={"title": "A"}),
        ToolFinished(id="tool", is_error=True),
    ]


def test_invocation_isolates_settings_and_limits_writes(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "personal"))
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-inherit")
    personal = tmp_path / "personal"
    personal.mkdir()
    (personal / "auth.json").write_text('{"tokens":{}}')
    (personal / "config.toml").write_text('notify = ["bad"]')
    session = tmp_path / "session"
    session.mkdir()
    memory = tmp_path / "memory.md"
    memory.write_text("Old fact")
    spec = TurnSpec(
        prompt="long prompt" * 5000,
        session_id="s1",
        resume=False,
        read_dirs=[tmp_path / "source"],
        write_files=[memory],
        diagram_tools=DiagramTools(Path("/bin/obis-mcp"), session),
    )
    invocation = CodexAdapter().invocation(spec, session)
    assert invocation.stdin == spec.prompt
    assert spec.prompt not in invocation.args
    assert "--dangerously-bypass-approvals-and-sandbox" not in invocation.args
    assert invocation.env and "OPENAI_API_KEY" not in invocation.env
    home = Path(invocation.env["CODEX_HOME"])
    assert home != personal
    assert (home / "auth.json").read_text() == (personal / "auth.json").read_text()
    assert (home / "auth.json").stat().st_mode & 0o777 == 0o600
    config = tomllib.loads((home / "config.toml").read_text())
    assert config["approval_policy"] == "never"
    assert "sandbox_mode" not in config
    grants = config["permissions"]["obis"]["filesystem"]
    assert grants[str(memory)] == "read"
    assert grants[str(session)] == "read"
    assert grants[str(session / "outputs")] == "write"
    assert config["features"]["plugins"] is False
    assert config["features"]["hooks"] is False
    assert config["shell_environment_policy"]["inherit"] == "none"
    assert "--strict-config" in invocation.args
    assert config["mcp_servers"]["specs"]["command"] == "/bin/obis-mcp"
    assert "project_memory" in config["mcp_servers"]
    assert memory.read_text() == "Old fact"
    spec.resume = True
    spec.conversation_id = "thread-id"
    resumed = CodexAdapter().invocation(spec, session)
    assert resumed.args[-3:] == ["resume", "thread-id", "-"]


def test_memory_tool_has_no_path_argument_and_refuses_replaced_location(tmp_path):
    memory = tmp_path / "memory.md"
    memory.touch()
    tool = ProjectMemory(memory)
    assert list(MemoryText.model_json_schema()["properties"]) == ["text"]
    tool.write("A useful fact")
    assert memory.read_text() == "A useful fact"
    other = tmp_path / "other.md"
    other.write_text("Unchanged")
    memory.unlink()
    memory.symlink_to(other)
    with pytest.raises(Exception, match="location changed"):
        tool.write("Changed")
    assert other.read_text() == "Unchanged"


def test_supported_quota_windows_and_unsupported_accounts():
    usage = codex_usage.parse(
        {
            "rateLimitsByLimitId": {
                "codex": {
                    "limitId": "codex",
                    "planType": "plus",
                    "primary": {"usedPercent": 25, "resetsAt": 1900000000},
                    "secondary": {"usedPercent": 60, "resetsAt": 1900500000},
                }
            }
        }
    )
    assert usage.available and usage.session and usage.weekly
    assert usage.session.used_percent == 25
    assert usage.weekly.resets_at == "1900500000"
    assert not codex_usage.parse({}).available
    assert not codex_usage.parse({"rateLimits": {"limitId": "other-account"}}).available


def test_quota_uses_the_documented_handshake_in_an_isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    personal = tmp_path / "personal"
    personal.mkdir()
    (personal / "auth.json").write_text('{"tokens":{}}')
    monkeypatch.setenv("CODEX_HOME", str(personal))
    cli = tmp_path / "codex"
    cli.write_text("""#!/usr/bin/python3
import sys,json,os
assert os.environ['CODEX_HOME'].endswith('/codex/usage')
assert json.loads(sys.stdin.readline())['method']=='initialize'
print(json.dumps({'id':1,'result':{}}),flush=True)
assert json.loads(sys.stdin.readline())['method']=='initialized'
assert json.loads(sys.stdin.readline())['method']=='account/rateLimits/read'
print(json.dumps({'id':2,'result':{'rateLimits':{'primary':{'usedPercent':12}}}}),flush=True)
""")
    cli.chmod(0o755)
    usage = codex_usage.fetch(cli)
    assert usage.available and usage.session and usage.session.used_percent == 12
    assert (personal / "auth.json").read_text() == '{"tokens":{}}'


def test_memory_fixture_reports_the_scoped_write():
    parser = Parser()
    events = [
        event
        for line in (FIXTURES / "memory.jsonl").read_text().splitlines()
        for event in parser(line)
    ]
    assert any(
        isinstance(e, ToolStarted) and e.name.endswith("project_memory_write") for e in events
    )
    assert ToolFinished(id="item_2", is_error=False) in events
