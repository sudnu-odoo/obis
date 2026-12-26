# ruff: noqa: E501
"""Screenshots end to end through a runtime: a fake runtime whose Odoo serves a static fake
Odoo site, real headless Chromium, and the `odoo_screenshots` tool driven by an MCP
client."""

import asyncio
import functools
import json
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from mcp import Client

from obis.core.project_databases import NEEDS_DATABASE_FILE
from obis.mcp.browser import screenshots
from obis.mcp.errors import ToolError, error_text
from obis.mcp.odoo_session import Page
from obis.mcp.server import SCENE_FILE, DiagramServer, mcp_server
from obis.mcp.shots import Capture, Shot, ShotScenario, Viewport, elements_to_json
from obis.runtime.runtime import Running

SITE = {
    "web/login/index.html": '<form action="/after/"><input name="login"><input name="password">'
    '<button type="submit">Go</button></form>',
    "after/index.html": '<body style="background:#714b67"><div class="o_action_manager">'
    "<div>Sales</div></div></body>",
    # Pages the assistant asks for, like Odoo serves them once logged in.
    "odoo/sales/index.html": """<body style="margin:0"><div class="o_action_manager"><div>
<table style="position:absolute;left:20px;top:100px"><tr><th data-name="partner_id">Customer</th></tr></table>
</div></div></body>""",
    "odoo/sales/3/index.html": """<body style="margin:0"><div class="o_action_manager"><div>
<label class="o_form_label" for="validity_date_0" style="position:absolute;left:470px;top:240px">Expiration</label>
<div class="o_field_widget" name="validity_date" style="position:absolute;left:590px;top:236px;width:295px;height:24px">Dec 17</div>
</div></div></body>""",
}


class FakeRuntime:
    """A runtime whose Odoo is a static folder served on a local port."""

    def __init__(self, site: Path) -> None:
        handler = functools.partial(_QuietHandler, directory=str(site))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.started: list[tuple[str, str]] = []
        self.made = ["specs_19_0_sale_management_demo"]
        self.protected = False

    def databases(self) -> list[str]:
        return list(self.made)

    def database_info(self, name: str) -> SimpleNamespace:
        return SimpleNamespace(
            name=name,
            version="19.0",
            modules=["sale_management"],
        )

    def is_protected(self, name: str) -> bool:
        return self.protected

    def install_missing(self, name: str, modules: list[str]) -> None:
        pass

    def touch_database(self, name: str) -> None:
        pass

    def ensure_running(self, version: str, database: str) -> Running:
        self.started.append((version, database))
        return Running(database, self.server.server_address[1])

    def stop_all(self) -> None:
        self.server.shutdown()


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def runtime(tmp_path: Path) -> Iterator[FakeRuntime]:
    site = tmp_path / "site"
    for name, body in SITE.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(body)
    fake = FakeRuntime(site)
    yield fake
    fake.stop_all()


async def test_takes_screenshots_of_a_local_odoo_into_the_session(
    runtime: FakeRuntime, tmp_path: Path
) -> None:
    folder = tmp_path / "session/screenshots"
    folder.mkdir(parents=True)
    running = runtime.ensure_running("19.0", "specs_19_0_sale_management_demo")
    shots = [
        Shot(page="/odoo/sales", out=folder / "sales_orders.png", viewport=Viewport(1200, 800)),
        Shot(page="/odoo/sales/3", out=folder / "quotation_form.png"),
    ]
    try:
        captures: list[Capture] = await asyncio.wait_for(screenshots(running.url(), shots), 120)
    except ToolError as error:
        if "Could not start Chrome" in str(error):
            pytest.skip(f"Chromium is not available: {error_text(error)}")
        raise

    assert runtime.started == [("19.0", "specs_19_0_sale_management_demo")]
    png = (folder / "sales_orders.png").read_bytes()
    assert int.from_bytes(png[16:20], "big") == 1200
    png = (folder / "quotation_form.png").read_bytes()
    assert int.from_bytes(png[16:20], "big") == 1440

    form = json.loads(elements_to_json(captures[1].map))
    assert any(e["name"] == "validity_date" for e in form), form
    assert any(e.anchor_text() == "column:partner_id" for e in captures[0].map), captures[0]


CHOSEN = "specs_19_0_sale_management_demo"
EMPTY = '{"type":"excalidraw","elements":[],"files":{}}'


def new_session(work: Path, session_json: str | None = None, database: str | None = None) -> Path:
    session = work / "session"
    (session / "screenshots").mkdir(parents=True)
    (session / SCENE_FILE).write_text(EMPTY)
    if session_json is not None:
        (session / "session.json").write_text(session_json)
    if database is not None:
        (session / "odoo.json").write_text(json.dumps({"database": database}))
    return session


async def take(session: Path, runtime: Any, args: dict[str, Any]) -> tuple[str, bool, Client]:
    client = Client(mcp_server(DiagramServer(session, runtime)))
    async with client:
        result = await client.call_tool("odoo_screenshots", args, read_timeout_seconds=120)
    answer = "".join(c.text for c in result.content if c.type == "text")
    return answer, bool(result.is_error), client


def skip_without_chromium(answer: str) -> None:
    if "Could not start Chrome" in answer:
        pytest.skip(f"Chromium is not available: {answer}")


async def test_takes_a_screenshot_through_the_tool_and_anchors_find_what_is_on_it(
    runtime: FakeRuntime, tmp_path: Path
) -> None:
    session = new_session(tmp_path, database=CHOSEN)
    args = {
        "version": "19.0",
        "modules": ["sale_management"],
        "pages": [
            {"page": "/odoo/sales", "name": "Sales orders!", "width": 1200, "height": 800},
            {"page": "/odoo/sales/3", "name": "quotation_form"},
        ],
    }
    async with Client(mcp_server(DiagramServer(session, runtime))) as client:
        result = await client.call_tool("odoo_screenshots", args, read_timeout_seconds=120)
        answer = "".join(c.text for c in result.content if c.type == "text")
        skip_without_chromium(answer)
        assert not result.is_error, answer
        assert "screenshots/sales_orders.png" in answer
        assert "screenshots/quotation_form.png" in answer
        png = (session / "screenshots/sales_orders.png").read_bytes()
        assert int.from_bytes(png[16:20], "big") == 1200
        saved = json.loads((session / "screenshots/quotation_form.json").read_text())
        assert any(e["name"] == "validity_date" for e in saved)
        assert "validity_date" in answer
        assert "column:partner_id" in answer
        placed = await client.call_tool(
            "diagram_add_image",
            {"path": "screenshots/quotation_form.png", "x": 0, "y": 0, "width": 720},
        )
        assert not placed.is_error
        image = placed.content[0].text.split()[2].rstrip(".")
        outlined = await client.call_tool(
            "diagram_add_highlight", {"image_id": image, "anchor": "validity_date"}
        )
        assert not outlined.is_error, outlined.content[0].text


async def test_screenshot_names_stay_inside_the_session(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    for name in ("../escape", "/etc/passwd", ""):
        args = {"version": "19.0", "modules": [], "pages": [{"page": "/odoo", "name": name}]}
        answer, refused, _ = await take(session, None, args)
        if name:
            assert ".." not in answer
        else:
            assert refused, "empty name accepted"
    assert not (tmp_path / "escape.png").exists()


async def test_a_session_with_a_chosen_database_takes_its_screenshots_there(
    runtime: FakeRuntime, tmp_path: Path
) -> None:
    session = new_session(tmp_path, database=CHOSEN)
    args = {
        "version": "18.0",
        "modules": ["sale_management"],
        "pages": [{"page": "/odoo/sales/3", "name": "quotation_form"}],
    }
    answer, refused, _ = await take(session, runtime, args)
    skip_without_chromium(answer)
    assert not refused, answer
    assert "Odoo 19.0" in answer
    assert "the session's database" in answer
    assert (session / "screenshots/quotation_form.png").exists()


QUOTATION = {
    "version": "18.0",
    "modules": ["sale_management"],
    "pages": [{"page": "/odoo/sales/3", "name": "quotation_form"}],
}


async def test_without_a_database_the_app_asks_the_person_for_a_version(
    runtime: FakeRuntime, tmp_path: Path
) -> None:
    session = new_session(tmp_path, session_json='{"version": "19.0"}')
    answer, refused, _ = await take(session, runtime, QUOTATION)
    assert refused, answer
    assert "pick a version" in answer
    assert (session / NEEDS_DATABASE_FILE).read_text() == "19.0", "the version to suggest"
    assert runtime.databases() == [CHOSEN], "no database is made"


async def test_a_protected_database_gets_no_records_in_a_state(
    runtime: FakeRuntime, tmp_path: Path
) -> None:
    runtime.protected = True
    session = new_session(tmp_path)
    (session / "odoo.json").write_text(json.dumps({"database": CHOSEN}))
    server = DiagramServer(session, runtime)  # type: ignore[arg-type]
    page = Page("/odoo/sales/3", "done", scenario=ShotScenario(setup="() => {}"))
    with pytest.raises(ToolError, match="kept as it is"):
        await server.shoot("19.0", [], [page], None)
