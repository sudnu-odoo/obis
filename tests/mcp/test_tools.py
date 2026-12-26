"""The server driven by a real MCP client over an in-memory connection."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult

from obis.core.assistant import SYSTEM_PROMPT
from obis.core.guides import GUIDES
from obis.mcp.server import SCENE_FILE, DiagramServer, mcp_server
from obis.runtime.runtime import Runtime

EMPTY = (
    '{"type":"excalidraw","version":2,"source":"x","elements":[],'
    '"appState":{"viewBackgroundColor":"#ffffff"},"files":{}}'
)
FIXTURE = Path(__file__).parents[1] / "fixtures" / "specs_mcp_tools.json"
INSTRUCTIONS = SYSTEM_PROMPT + "".join(text for _, text in GUIDES)


def png(width: int, height: int) -> bytes:
    head = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
    return head + width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])


@pytest.fixture
def session(tmp_path: Path) -> Path:
    (tmp_path / SCENE_FILE).write_text(EMPTY)
    (tmp_path / "screenshots").mkdir()
    return tmp_path


def connect(session_dir: Path) -> Client:
    return Client(mcp_server(DiagramServer(session_dir)))


async def call(client: Client, tool: str, args: dict[str, Any]) -> CallToolResult:
    return await client.call_tool(tool, args, read_timeout_seconds=10)


def text(result: CallToolResult) -> str:
    return "".join(c.text for c in result.content if c.type == "text")


def scene(session: Path) -> dict[str, Any]:
    return json.loads((session / SCENE_FILE).read_text())


def id_in(answer: str) -> str:
    """The id quoted in a tool answer like `Added box abc123.`"""
    return answer.split()[2].rstrip(".")


def element(session: Path, element_id: str) -> dict[str, Any]:
    return next(e for e in scene(session)["elements"] if e["id"] == element_id)


async def test_offers_exactly_the_recorded_tools(session: Path) -> None:
    async with connect(session) as client:
        expected = json.loads(FIXTURE.read_text())
        listed = await client.list_tools()
        got = sorted(
            (
                {"name": t.name, "description": t.description, "inputSchema": t.input_schema}
                for t in listed.tools
            ),
            key=lambda t: t["name"],
        )
        assert got == sorted(expected["tools"], key=lambda t: t["name"])
        assert client.server_info is not None
        assert (client.server_info.name, client.server_info.version) == (
            expected["name"],
            expected["version"],
        )
        assert client.instructions == expected["instructions"]


async def test_builds_a_diagram_on_disk(session: Path) -> None:
    async with connect(session) as client:
        a = await call(client, "diagram_add_box", {"label": "Sales order", "color": "blue"})
        assert not a.is_error, text(a)
        b = await call(client, "diagram_add_box", {"label": "Delivery"})
        arrow = await call(
            client,
            "diagram_add_arrow",
            {"from_id": id_in(text(a)), "to_id": id_in(text(b)), "label": "plans"},
        )
        assert not arrow.is_error, text(arrow)
        kinds = [e["type"] for e in scene(session)["elements"]]
        assert kinds.count("rectangle") == 2
        assert kinds.count("arrow") == 1
        listed = json.loads(text(await call(client, "diagram_summary", {})))
        assert any(e["text"] == "Sales order" for e in listed)
        assert any(e["kind"] == "arrow" and e["text"] == "plans" for e in listed)


async def test_text_frames_moves_and_deletes(session: Path) -> None:
    async with connect(session) as client:
        frame = id_in(
            text(
                await call(
                    client, "diagram_add_frame", {"name": "Form", "width": 600, "height": 400}
                )
            )
        )
        boxed = id_in(
            text(
                await call(
                    client,
                    "diagram_add_box",
                    {"label": "Field", "x": 20, "y": 20, "frame_id": frame},
                )
            )
        )
        title = id_in(
            text(await call(client, "diagram_add_text", {"text": "Title", "font_size": 32}))
        )
        renamed = await call(client, "diagram_set_text", {"id": boxed, "text": "Delivery window"})
        assert not renamed.is_error
        assert not (await call(client, "diagram_move", {"id": title, "x": 0, "y": -80})).is_error
        deleted = await call(client, "diagram_delete", {"ids": [title]})
        assert "1" in text(deleted)
        summary = json.loads(text(await call(client, "diagram_summary", {})))
        assert len(summary) == 2
        assert any(e["text"] == "Delivery window" and e["frame"] == frame for e in summary)


async def test_images_come_from_the_session_folder_only(
    session: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    async with connect(session) as client:
        (session / "screenshots/form.png").write_bytes(png(800, 600))
        outside = tmp_path_factory.mktemp("outside") / "x.png"
        outside.write_bytes(png(800, 600))
        ok = await call(client, "diagram_add_image", {"path": "screenshots/form.png", "width": 400})
        assert not ok.is_error, text(ok)
        assert len(scene(session)["files"]) == 1
        for path in (str(outside), "../outside.png", "screenshots/missing.png"):
            refused = await call(client, "diagram_add_image", {"path": path})
            assert refused.is_error, f"accepted {path}"


async def test_mistakes_come_back_as_tool_errors_the_assistant_can_read(session: Path) -> None:
    async with connect(session) as client:
        bad_color = await call(client, "diagram_add_box", {"label": "x", "color": "chartreuse"})
        assert bad_color.is_error
        assert "blue" in text(bad_color), "lists valid colours"
        missing = await call(client, "diagram_add_arrow", {"from_id": "nope", "to_id": "nope2"})
        assert missing.is_error and "nope" in text(missing)
        assert scene(session)["elements"] == [], "failed calls change nothing"


async def test_wrong_arguments_are_a_tool_error(session: Path) -> None:
    async with connect(session) as client:
        result = await call(client, "diagram_move", {"id": "x"})
        assert result.is_error
        assert "diagram_move" in text(result)


async def test_a_missing_diagram_file_is_reported(tmp_path: Path) -> None:
    async with connect(tmp_path) as client:
        result = await call(client, "diagram_summary", {})
        assert result.is_error
        assert "no diagram file" in text(result)


async def test_escaped_line_breaks_become_real_ones(session: Path) -> None:
    async with connect(session) as client:
        boxed = await call(client, "diagram_add_box", {"label": "Quotation\\n(status: draft)"})
        note = await call(client, "diagram_add_text", {"text": "a\\nb"})
        assert not boxed.is_error and not note.is_error
        texts = [e["originalText"] for e in scene(session)["elements"] if "originalText" in e]
        assert texts == ["Quotation\n(status: draft)", "a\nb"]


async def test_screenshots_need_the_runtime(session: Path) -> None:
    async with connect(session) as client:
        result = await call(
            client,
            "odoo_screenshots",
            {"version": "19.0", "modules": [], "pages": [{"page": "/odoo", "name": "home"}]},
        )
        assert result.is_error
        assert "runtime" in text(result)


async def test_the_graph_needs_the_runtime(session: Path) -> None:
    async with connect(session) as client:
        result = await call(client, "odoo_model", {"model": "sale.order", "version": "20.0"})
        assert result.is_error
        assert "runtime" in text(result)


async def test_a_version_that_is_not_here_names_those_that_are(
    session: Path, tmp_path: Path
) -> None:
    runtime = Runtime(tmp_path / "runtime")
    source = runtime.source_dir("19.0")
    (source / "odoo").mkdir(parents=True)
    (source / "odoo-bin").write_text("")
    (source / "odoo" / "release.py").write_text("")
    async with Client(mcp_server(DiagramServer(session, runtime))) as client:
        args = {"from_version": "16.0", "to_version": "19.0", "module": "sale"}
        result = await call(client, "odoo_compare", args)
        assert result.is_error
        assert "Odoo 16.0 is not on this computer" in text(result)
        assert "19.0" in text(result)


async def test_box_answers_tell_the_real_size(session: Path) -> None:
    async with connect(session) as client:
        answer = text(
            await call(client, "diagram_add_box", {"label": "Confirm", "width": 120, "height": 40})
        )
        assert answer.endswith("(120x40)."), answer


async def screenshot_on_scene(client: Client, session: Path) -> str:
    """A 1000x500 screenshot in the session folder, placed at half size; returns its id."""
    (session / "screenshots/form.png").write_bytes(png(1000, 500))
    added = await call(
        client,
        "diagram_add_image",
        {"path": "screenshots/form.png", "x": 0, "y": 0, "width": 500},
    )
    return id_in(text(added))


def tip_of(arrow: dict[str, Any]) -> tuple[float, float]:
    last = arrow["points"][-1]
    return arrow["x"] + last[0], arrow["y"] + last[1]


async def test_annotations_point_at_spots_on_a_screenshot(session: Path) -> None:
    async with connect(session) as client:
        shot = await screenshot_on_scene(client, session)
        note = id_in(
            text(
                await call(
                    client,
                    "diagram_add_text",
                    {"text": "New field", "x": 600, "y": 0, "color": "red"},
                )
            )
        )
        assert element(session, note)["strokeColor"] == "#e03131"
        pointer = await call(
            client, "diagram_add_pointer", {"from_id": note, "image_id": shot, "x": 400, "y": 100}
        )
        assert not pointer.is_error, text(pointer)
        assert tip_of(element(session, id_in(text(pointer)))) == (200.0, 50.0)
        highlight = await call(
            client,
            "diagram_add_highlight",
            {"image_id": shot, "x": 200, "y": 100, "width": 300, "height": 50},
        )
        assert not highlight.is_error, text(highlight)
        h = element(session, id_in(text(highlight)))
        assert (h["x"], h["width"]) == (100.0, 150.0)
        assert h["backgroundColor"] == "transparent"


async def test_annotation_mistakes_are_readable(session: Path) -> None:
    async with connect(session) as client:
        bad = await call(client, "diagram_add_pointer", {"from_id": "nope", "x": 1, "y": 1})
        assert bad.is_error
        assert "nope" in text(bad)
        colour = await call(client, "diagram_add_text", {"text": "x", "color": "pink"})
        assert "Unknown colour" in text(colour)


async def test_every_tool_the_spec_skill_names_exists(session: Path) -> None:
    async with connect(session) as client:
        offered = {t.name for t in (await client.list_tools()).tools}
        named = {
            w
            for w in re.split(r"[^A-Za-z0-9_]", INSTRUCTIONS)
            if w.startswith(("diagram_", "odoo_", "spec_build"))
        }
        assert len(named) >= 5, f"the instructions should name the tools: {named}"
        assert named <= offered, f"the instructions name unknown tools {named - offered}"


async def test_text_can_be_placed_on_a_screenshot_in_its_own_pixels(session: Path) -> None:
    async with connect(session) as client:
        shot = await screenshot_on_scene(client, session)
        label = await call(
            client,
            "diagram_add_text",
            {"text": "Delivery Window", "image_id": shot, "x": 400, "y": 100, "font_size": 16},
        )
        assert not label.is_error, text(label)
        e = element(session, id_in(text(label)))
        assert (e["x"], e["y"]) == (200.0, 50.0)


async def test_answers_warn_about_overlaps(session: Path) -> None:
    async with connect(session) as client:
        title = id_in(
            text(
                await call(
                    client, "diagram_add_text", {"text": "Title", "x": 0, "y": 0, "font_size": 36}
                )
            )
        )
        clean = await call(client, "diagram_add_box", {"label": "Far away", "x": 0, "y": 500})
        assert "overlaps" not in text(clean)
        answer = text(await call(client, "diagram_add_box", {"label": "Mockup", "x": 10, "y": 5}))
        assert "overlaps" in answer and title in answer
        moved = await call(client, "diagram_move", {"id": id_in(answer), "x": 600, "y": 0})
        assert "overlaps" not in text(moved)


async def mapped_screenshot(client: Client, session: Path) -> str:
    """A screenshot with its map of what is on it, as odoo_screenshots saves them."""
    image = await screenshot_on_scene(client, session)
    shot_map = [
        {"kind": "label", "name": "validity_date", "text": "Expiration", "x": 470, "y": 240,
         "w": 80, "h": 20},
        {"kind": "field", "name": "validity_date", "text": "Dec 17", "x": 590, "y": 236,
         "w": 300, "h": 24},
    ]  # fmt: skip
    (session / "screenshots/form.json").write_text(json.dumps(shot_map))
    return image


async def test_annotations_can_target_what_is_on_the_screenshot_by_name(session: Path) -> None:
    async with connect(session) as client:
        shot = await mapped_screenshot(client, session)
        h = await call(
            client, "diagram_add_highlight", {"image_id": shot, "anchor": "validity_date"}
        )
        assert not h.is_error, text(h)
        outline = element(session, id_in(text(h)))
        assert (outline["x"], outline["y"]) == (293.0, 116.0)
        assert (outline["width"], outline["height"]) == (154.0, 16.0)
        t = await call(
            client,
            "diagram_add_text",
            {
                "text": "Delivery Window",
                "image_id": shot,
                "anchor": "label:validity_date",
                "place": "below",
                "font_size": 16,
            },
        )
        assert not t.is_error, text(t)
        placed = element(session, id_in(text(t)))
        assert (placed["x"], placed["y"]) == (235.0, 134.0)
        note = await call(
            client, "diagram_add_text", {"text": "note", "x": 700, "y": 0, "color": "red"}
        )
        p = await call(
            client,
            "diagram_add_pointer",
            {"from_id": id_in(text(note)), "image_id": shot, "anchor": "validity_date"},
        )
        assert not p.is_error, text(p)
        assert tip_of(element(session, id_in(text(p)))) == (445.0, 124.0)


async def test_an_unknown_anchor_says_what_can_be_targeted(session: Path) -> None:
    async with connect(session) as client:
        shot = await mapped_screenshot(client, session)
        r = await call(client, "diagram_add_highlight", {"image_id": shot, "anchor": "partner_id"})
        assert r.is_error
        assert "field:validity_date" in text(r)
        r = await call(client, "diagram_add_highlight", {"anchor": "validity_date"})
        assert r.is_error
        assert "image_id" in text(r)


async def test_spec_build_lays_out_a_plan_in_one_call(session: Path) -> None:
    async with connect(session) as client:
        plan = {
            "title": "Approval matrix",
            "need": "Expenses go through department and finance approval.",
            "context": ["Odoo.sh 19.0"],
            "version": "19.0",
            "sections": [{"title": "Expense flow", "text": ["1. Draft", "2. Dept review"]}],
            "tests": ["Employee: submits -> Dept review"],
        }
        result = await call(client, "spec_build", plan)
        assert not result.is_error, text(result)
        assert "Built the spec" in text(result)

        def count() -> int:
            return sum(1 for e in scene(session)["elements"] if e.get("isDeleted") is not True)

        first = count()
        assert first >= 5
        await call(client, "spec_build", plan)
        assert count() == first, "replaced, not added twice"


async def test_spec_build_with_screens_needs_the_local_odoo(session: Path) -> None:
    async with connect(session) as client:
        result = await call(
            client,
            "spec_build",
            {
                "title": "T",
                "need": "N",
                "version": "19.0",
                "sections": [{"title": "S", "screens": [{"name": "form", "page": "/odoo/sales"}]}],
            },
        )
        assert result.is_error
        assert "not available" in text(result)


async def test_another_plan_s_warnings_are_still_to_be_fixed(session: Path) -> None:
    async with connect(session) as client:

        def plan(title: str) -> dict[str, Any]:
            return {
                "title": title,
                "need": "Expenses go through approval.",
                "version": "19.0",
                "sections": [{"title": "Flow", "text": ["Blocked when self.amount() is high"]}],
            }

        first = text(await call(client, "spec_build", plan("Approval matrix")))
        assert "Fix these" in first
        again = text(await call(client, "spec_build", plan("Approval matrix")))
        assert "no need to build again" in again
        other = text(await call(client, "spec_build", plan("Delivery deadline")))
        assert "Fix these" in other


async def test_screenshots_with_the_same_file_name_are_refused(session: Path) -> None:
    async with connect(session) as client:
        r = await call(
            client,
            "odoo_screenshots",
            {
                "version": "19.0",
                "modules": [],
                "pages": [
                    {"page": "/odoo/sales", "name": "Quotation form"},
                    {"page": "/odoo/sales/1", "name": "quotation_form"},
                ],
            },
        )
        assert r.is_error
        assert "same file name" in text(r)
