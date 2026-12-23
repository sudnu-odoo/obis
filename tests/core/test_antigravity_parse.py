import json
from pathlib import Path

import pytest

from odoo_ai.core.antigravity import parse_line
from odoo_ai.core.events import (
    ChatEvent,
    Conversation,
    Finished,
    TextDelta,
    ToolFinished,
    ToolStarted,
    Usage,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"

MCP_CALL = json.dumps(
    {
        "event": "step_update",
        "step_update": {
            "conversation_id": "c",
            "step_index": 4,
            "state": "ACTIVE",
            "step_type": "tool",
            "tool_name": "call_mcp_tool",
            "tool_info": {
                "name": "call_mcp_tool",
                "parameters": {
                    "Arguments": {"a": 1},
                    "ServerName": "specs",
                    "ToolName": "diagram_summary",
                },
            },
        },
    }
)


def replay(name: str) -> list[ChatEvent]:
    lines = (FIXTURES / name).read_text().splitlines()
    return [e for line in lines for e in parse_line(line)]


def text_of(events: list[ChatEvent]) -> str:
    return "".join(e.text for e in events if isinstance(e, TextDelta))


@pytest.mark.parametrize(
    "line",
    [
        "",
        "not json",
        json.dumps(
            {"event": "step_update", "step_update": {"step_type": "user_input", "state": "DONE"}}
        ),
        json.dumps(
            {
                "event": "step_update",
                "step_update": {"step_type": "agent_response", "state": "DONE", "text_delta": ""},
            }
        ),
        '{"event":"something_new"}',
    ],
)
def test_noise_is_ignored(line):
    assert parse_line(line) == []


def test_mcp_calls_are_named_like_claudes():
    assert parse_line(MCP_CALL) == [
        ToolStarted(id="c:4", name="mcp__specs__diagram_summary", input={"a": 1})
    ]


def test_a_failed_tool_step_is_an_error():
    line = json.dumps(
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "c",
                "step_index": 4,
                "state": "ERROR",
                "step_type": "tool",
                "tool_name": "call_mcp_tool",
                "tool_info": {},
            },
        }
    )
    assert parse_line(line) == [ToolFinished(id="c:4", is_error=True)]


def test_init_without_a_conversation_id_yields_nothing():
    assert parse_line('{"event":"init","conversation_id":"","init":{}}') == []


def test_recorded_plain_answer():
    events = replay("agy_answer.jsonl")
    assert events[0] == Conversation(id="477b1bb0-3c48-4ffc-9992-992a22c2142e")
    assert text_of(events) == "Hello there, friend!\n"
    assert events[-2:] == [
        Usage(input_tokens=9538, output_tokens=183),
        Finished(is_error=False, message=None),
    ]


def test_recorded_run_with_one_tool_call():
    events = replay("agy_read_tool.jsonl")
    id = "2b27c3b2-dade-4994-93db-adb0dfdb7252:2"
    started = ToolStarted(id=id, name="read_file", input={"Path": "/work/note.txt"})
    assert events.index(started) < events.index(ToolFinished(id=id, is_error=False))
    assert "hello" in text_of(events)
    # Cache reads count as input, like Claude's usage.
    assert Usage(input_tokens=12050 + 7492, output_tokens=698) in events
    assert events[-1] == Finished(is_error=False, message=None)


def test_recorded_failure_carries_the_message():
    last = replay("agy_bad_model.jsonl")[-1]
    assert isinstance(last, Finished) and last.is_error
    assert "nonsense-model" in (last.message or "")
