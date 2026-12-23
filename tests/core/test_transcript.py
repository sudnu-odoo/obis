from odoo_ai.core.events import Finished, TextDelta, ToolFinished, ToolStarted
from odoo_ai.core.transcript import Assistant, Error, Tool, TurnRecorder, User


def record(events: list) -> list:
    recorder = TurnRecorder()
    for event in events:
        recorder.push(event)
    return recorder.finish()


def test_deltas_join_into_one_reply():
    got = record([TextDelta(text="Hel"), TextDelta(text="lo"), Finished(is_error=False)])
    assert got == [Assistant(text="Hello")]


def test_tools_split_the_reply_in_order():
    got = record(
        [
            TextDelta(text="Let me look."),
            ToolStarted(id="1", name="Read", input={}),
            ToolFinished(id="1", is_error=True),
            TextDelta(text="Done."),
            Finished(is_error=False),
        ]
    )
    assert got == [
        Assistant(text="Let me look."),
        Tool(name="Read", is_error=True),
        Assistant(text="Done."),
    ]


def test_parallel_tool_results_match_by_id():
    got = record(
        [
            ToolStarted(id="a", name="a", input={}),
            ToolStarted(id="b", name="b", input={}),
            ToolFinished(id="a", is_error=True),
            ToolFinished(id="b", is_error=False),
        ]
    )
    assert got == [Tool(name="a", is_error=True), Tool(name="b", is_error=False)]


def test_failure_is_recorded_after_partial_text():
    got = record([TextDelta(text="Partial"), Finished(is_error=True, message="Stopped")])
    assert got == [Assistant(text="Partial"), Error(message="Stopped")]


def test_unfinished_text_is_kept():
    assert record([TextDelta(text="cut")]) == [Assistant(text="cut")]


def test_serialises_with_role_tag():
    assert User(text="hi").model_dump_json() == '{"role":"user","text":"hi"}'
