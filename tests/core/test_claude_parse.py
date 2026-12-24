import json
from pathlib import Path

import pytest

from obis.core.claude import parse_line
from obis.core.events import (
    Compacted,
    ContextSize,
    Finished,
    PlanUsage,
    PlanWindow,
    TextDelta,
    ToolFinished,
    ToolStarted,
    Usage,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"


def test_text_delta_from_partial_stream_event():
    line = json.dumps(
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "Hel"},
            },
        }
    )
    assert parse_line(line) == [TextDelta(text="Hel")]


def test_tool_use_from_assistant_message():
    line = json.dumps(
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/a"}}
                ]
            },
        }
    )
    assert parse_line(line) == [ToolStarted(id="t1", name="Read", input={"file_path": "/a"})]


def test_a_failure_without_a_message_says_so_like_antigravity():
    assert parse_line('{"type":"result","is_error":true}') == [
        Finished(is_error=True, message="Something went wrong.")
    ]


def test_assistant_text_is_not_repeated():
    line = json.dumps(
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "done"}]}}
    )
    assert parse_line(line) == []


def test_tool_result_success_and_error():
    ok = json.dumps(
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x"}]},
        }
    )
    err = json.dumps(
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t2",
                        "content": "boom",
                        "is_error": True,
                    }
                ]
            },
        }
    )
    assert parse_line(ok) == [ToolFinished(id="t1", is_error=False)]
    assert parse_line(err) == [ToolFinished(id="t2", is_error=True)]


def test_successful_result_finishes_turn():
    line = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done"})
    assert parse_line(line) == [Finished(is_error=False, message=None)]


def test_result_reports_usage_including_cache_tokens_before_finishing():
    line = json.dumps(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "usage": {
                "input_tokens": 4,
                "cache_read_input_tokens": 100,
                "cache_creation_input_tokens": 20,
                "output_tokens": 9,
            },
        }
    )
    assert parse_line(line) == [
        Usage(input_tokens=124, output_tokens=9),
        Finished(is_error=False, message=None),
    ]


def test_failed_result_carries_a_message():
    line = '{"type":"result","subtype":"error_max_turns","is_error":true}'
    assert parse_line(line) == [Finished(is_error=True, message="error_max_turns")]
    line = json.dumps(
        {"type": "result", "subtype": "success", "is_error": True, "result": "Invalid API key"}
    )
    assert parse_line(line) == [Finished(is_error=True, message="Invalid API key")]


@pytest.mark.parametrize(
    "line",
    [
        "",
        "not json",
        '{"type":"system","subtype":"init","session_id":"s"}',
        '{"type":"rate_limit_event"}',
        '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed"}}',
        json.dumps(
            {
                "type": "stream_event",
                "event": {
                    "type": "content_block_delta",
                    "delta": {"type": "input_json_delta", "partial_json": "{"},
                },
            }
        ),
    ],
)
def test_noise_is_ignored(line):
    assert parse_line(line) == []


def test_rate_limit_event_reports_plan_usage():
    line = json.dumps(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "allowed",
                "unifiedWindows": {
                    "five_hour": {"utilization": 0.21, "resetsAt": 1794916800, "status": "allowed"},
                    "seven_day": {"utilization": 0.71, "resetsAt": 1794952800, "status": "allowed"},
                },
            },
        }
    )
    assert parse_line(line) == [
        PlanUsage(
            five_hour=PlanWindow(utilization=0.21, resets_at=1794916800),
            seven_day=PlanWindow(utilization=0.71, resets_at=1794952800),
        )
    ]


def test_recorded_run_with_one_tool_call():
    lines = (FIXTURES / "claude_read_tool.jsonl").read_text().splitlines()
    events = [e for line in lines for e in parse_line(line)]
    tool = "toolu_015H4AjibagAfkbQuxvvA9d2"
    assert events == [
        ToolStarted(id=tool, name="Read", input={"file_path": "/work/note.txt"}),
        ToolFinished(id=tool, is_error=False),
        TextDelta(text="done"),
        Finished(is_error=False, message=None),
    ]


def test_each_step_tells_how_long_the_conversation_is():
    usage = {
        "input_tokens": 2,
        "cache_creation_input_tokens": 3557,
        "cache_read_input_tokens": 1701,
        "output_tokens": 4,
    }
    line = json.dumps({"type": "assistant", "message": {"content": [], "usage": usage}})
    assert parse_line(line) == [ContextSize(tokens=5264)]


def test_the_result_tells_what_fits_in_the_model_that_answered():
    line = json.dumps(
        {
            "type": "result",
            "subtype": "success",
            "usage": {"input_tokens": 1, "output_tokens": 2},
            "modelUsage": {
                "helper": {"outputTokens": 20, "contextWindow": 200_000},
                "main": {"outputTokens": 900, "contextWindow": 1_000_000},
            },
        }
    )
    assert parse_line(line)[0] == Usage(input_tokens=1, output_tokens=2, context_window=1_000_000)


def test_shortening_the_conversation_is_told_with_what_is_left():
    line = json.dumps(
        {
            "type": "system",
            "subtype": "compact_boundary",
            "compact_metadata": {"pre_tokens": 90416, "post_tokens": 3246},
        }
    )
    assert parse_line(line) == [Compacted(), ContextSize(tokens=3246)]
