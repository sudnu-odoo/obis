"""Correcting the plan built last instead of sending it again."""

import json
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from obis.mcp.errors import ToolError
from obis.mcp.plan import apply_changes
from obis.mcp.plan.change import Change
from obis.mcp.server import SCENE_FILE, DiagramServer, mcp_server

PLAN = {
    "title": "Contracts",
    "need": "Track changes",
    "version": "20.0",
    "sections": [
        {
            "title": "Form",
            "screens": [{"name": "form", "page": "/x", "notes": [{"lines": ["old"]}]}],
        }
    ],
    "tests": ["one", "two"],
}


def changed(*changes: dict[str, Any]) -> dict[str, Any]:
    plan = json.loads(json.dumps(PLAN))
    apply_changes(plan, [Change.model_validate(c) for c in changes])
    return plan


def test_items_are_found_by_name_or_place() -> None:
    plan = changed(
        {"at": "screens/form/notes/0/lines", "value": ["new"]},
        {"at": "sections/Form/text", "value": ["Short."]},
        {"at": "tests/0", "remove": True},
        {"at": "tests/+", "value": "three"},
    )
    assert plan["sections"][0]["screens"][0]["notes"][0]["lines"] == ["new"]
    assert plan["sections"][0]["text"] == ["Short."]
    assert plan["tests"] == ["two", "three"]


def test_a_whole_screen_is_replaced_or_taken_out_by_its_name() -> None:
    other = {"name": "list", "page": "/y"}
    assert changed({"at": "screens/form", "value": other})["sections"][0]["screens"] == [other]
    assert changed({"at": "screens/form", "remove": True})["sections"][0]["screens"] == []


@pytest.mark.parametrize(
    ("at", "says"),
    [
        ("screens/list/notes", 'no screen is called "list". There are: form'),
        ("tests/9", "the list has 2 items"),
        ("prototype/fields/0", 'there is no "prototype"'),
        ("screens", 'no screen is called ""'),
    ],
)
def test_a_wrong_place_says_what_there_is(at: str, says: str) -> None:
    with pytest.raises(ToolError) as error:
        changed({"at": at, "value": "x"})
    assert says in str(error.value)


async def call(client: Client, tool: str, args: dict[str, Any]) -> tuple[str, bool]:
    result = await client.call_tool(tool, args)
    return "".join(c.text for c in result.content if c.type == "text"), bool(result.is_error)


async def test_the_plan_is_kept_between_messages_and_rebuilt_corrected(tmp_path: Path) -> None:
    (tmp_path / SCENE_FILE).write_text('{"type":"excalidraw","elements":[],"files":{}}')
    simple = {**PLAN, "sections": [{"title": "Flow", "text": ["Old text"]}]}
    async with Client(mcp_server(DiagramServer(tmp_path))) as client:
        nothing, refused = await call(client, "spec_change", {"changes": []})
        assert refused
        assert "use spec_build" in nothing
        await call(client, "spec_build", simple)
    async with Client(mcp_server(DiagramServer(tmp_path))) as client:
        change = {"at": "sections/Flow/text/0", "value": "New text"}
        answer, refused = await call(client, "spec_change", {"changes": [change]})
        assert not refused, answer
        broken = {"at": "sections", "value": "none"}
        answer, refused = await call(client, "spec_change", {"changes": [broken]})
        assert refused
        assert "Nothing was changed" in answer
    elements = json.loads((tmp_path / SCENE_FILE).read_text())["elements"]
    texts = [e.get("text") for e in elements if not e.get("isDeleted")]
    assert "New text" in texts
    assert "Old text" not in texts


async def test_a_refused_plan_can_be_corrected_without_sending_it_again(tmp_path: Path) -> None:
    (tmp_path / SCENE_FILE).write_text('{"type":"excalidraw","elements":[],"files":{}}')
    bad = {**PLAN, "sections": [{"title": "Flow"}], "links": [{"from": "a", "to": "b"}]}
    async with Client(mcp_server(DiagramServer(tmp_path))) as client:
        answer, refused = await call(client, "spec_build", bad)
        assert refused
        assert "spec_change" in answer
        fix = {"at": "links", "remove": True}
        answer, refused = await call(client, "spec_change", {"changes": [fix]})
        assert not refused, answer
