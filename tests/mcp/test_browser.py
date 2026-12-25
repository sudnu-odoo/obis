# ruff: noqa: E501
"""Real headless Chromium against a tiny fake Odoo served by the test."""

import asyncio
import base64
import json
import threading
import time
from collections.abc import Iterator, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from obis.mcp.browser import screenshot, screenshots, undo_after
from obis.mcp.errors import ToolError, error_text
from obis.mcp.page_scripts import elements_js
from obis.mcp.shots import (
    KINDS,
    Capture,
    Element,
    Kind,
    Shot,
    ShotScenario,
    Viewport,
    content_height,
)

LOGIN = """<html><body><form action="/after" method="get">
<input name="login"><input name="password" type="password"><button type="submit">Log in</button>
</form></body></html>"""

# Like Odoo, the view appears a moment after the page loads.
AFTER = """<html><body style="background:#714b67"><div class="o_action_manager"></div>
<script>setTimeout(() => {
  document.querySelector('.o_action_manager').innerHTML = '<div class="o_view_controller">Sales</div>';
}, 300);</script></body></html>"""

# An Odoo-like form and list at known positions (absolute, so they are exact).
FORM = """<html><body style="margin:0"><div class="o_action_manager"><div class="o_view_controller">
<label class="o_form_label" for="validity_date_0" style="position:absolute;left:470px;top:240px;width:80px;height:20px">Expiration</label>
<div class="o_field_widget" name="validity_date" style="position:absolute;left:590px;top:236px;width:295px;height:24px">Dec 17</div>
<button name="action_confirm" style="position:absolute;left:147px;top:116px;width:82px;height:36px">Confirm</button>
<table style="position:absolute;left:20px;top:400px"><tr><th data-name="product_id" style="width:300px;height:30px">Product</th></tr></table>
<div class="o_field_widget" name="hidden_one" style="display:none">x</div>
</div></div></body></html>"""

# A form with a notebook: like Odoo, only the open tab's fields are on the page.
TABS = """<html><body style="margin:0"><div class="o_action_manager"><div class="o_view_controller">
<div class="o_field_widget" name="partner_id" style="position:absolute;left:50px;top:60px;width:200px;height:24px">Azure</div>
<div class="o_notebook" style="position:absolute;left:20px;top:120px">
<ul class="nav"><li><a class="nav-link active" href="#" onclick="show(0);return false">Order Lines</a></li>
<li><a class="nav-link" href="#" onclick="show(1);return false">Approval</a></li></ul>
<div id="page" style="width:600px;height:200px"></div></div>
</div></div><script>
const pages = ['<div class="o_field_widget" name="order_line" style="width:500px;height:40px">Lines</div>',
  '<div class="o_field_widget" name="x_approved_by" style="width:200px;height:24px">Mitchell</div>'];
function show(i) { document.getElementById('page').innerHTML = pages[i];
  document.querySelectorAll('.nav-link').forEach((t, at) => t.classList.toggle('active', at === i)); }
show(0);
</script></body></html>"""

# Two tabs whose lines share a column's name, and a smart button with its count.
SAME_NAMES = """<html><body style="margin:0"><div class="o_action_manager"><div class="o_view_controller">
<button name="bills" style="width:200px;height:40px" onclick="this.name='clicked'"><div>1</div><div>Vendor Bills</div></button>
<div class="o_notebook"><a class="nav-link active" href="#" onclick="show(0);return false">Lines</a>
<a class="nav-link" href="#" onclick="show(1);return false">Adendum</a>
<a class="nav-link" href="#" onclick="show(2);return false">Down Payment</a>
<table id="page"></table></div></div></div><script>
const names = [['x_volume'], ['x_amount', 'x_reason'], ['x_amount', 'x_remaining']];
function show(i) { document.getElementById('page').innerHTML = '<tr>' + names[i].map(
  (n) => '<th data-name="' + n + '" style="width:200px;height:30px">' + n + '</th>').join('') + '</tr>';
  document.querySelectorAll('.nav-link').forEach((t, at) => t.classList.toggle('active', at === i)); }
show(0);
</script></body></html>"""

# A table wider than its sheet, whose own box grew with it: cut off at the window's edge.
WIDE = (
    """<html><body style="margin:0"><div class="o_action_manager"><div class="o_view_controller">
<div class="o_form_sheet_bg" style="max-width:900px;overflow:hidden"><div class="o_form_sheet"><div class="o_notebook" style="width:100%">
<a class="nav-link active" href="#" onclick="return false">Lines</a>
<div class="o_list_renderer" style="width:max-content"><table class="o_list_table"><tr>"""
    + "".join(
        f'<th data-name="x_{n}" style="min-width:200px;height:30px;background:#c00">Column {n}</th>'
        for n in range(9)
    )
    + """</tr></table></div></div></div></div></div></div></body></html>"""
)

# A form with its chatter beside it.
CHATTER = """<html><head></head><body style="margin:0"><div class="o_action_manager"><div class="o_view_controller">
<div class="o_field_widget" name="partner_id" style="position:absolute;left:50px;top:100px;width:200px;height:24px">Azure</div>
<div class="o-mail-Form-chatter" style="position:absolute;left:600px;top:0;width:300px;height:400px">
<div class="o-mail-Activity">Grant Approval</div></div>
</div></div></body></html>"""

# A report as /report/html serves it: no Odoo web client around it, and no fields, so its
# visible texts are what can be pointed at.
REPORT = """<html><body style="margin:0"><main><div class="article"><div class="page">
<h2 style="position:absolute;left:60px;top:500px;margin:0;font-size:20px">Quotation # S00003</h2>
<span style="position:absolute;left:470px;top:440px">Ready Mat</span>
</div></div></main></body></html>"""

# A page that opens a dialog, which blocks the browser until someone answers it.
ALERT = """<html><body><div class="o_action_manager"><div class="o_view_controller">Alert</div></div>
<script>setTimeout(() => alert('Something went wrong'), 100);</script></body></html>"""

ROUTES = [
    (" /after", AFTER),
    (" /odoo/sales", AFTER),
    (" /tabs", TABS),
    (" /same_names", SAME_NAMES),
    (" /wide", WIDE),
    (" /chatter", CHATTER),
    (" /form", FORM),
    (" /alert", ALERT),
    (" /report", REPORT),
    (" /web/login", LOGIN),
]


class FakeOdoo:
    """Serves the fake Odoo; records the request lines it received."""

    def __init__(self) -> None:
        seen: list[str] = []
        self.seen = seen

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                line = self.requestline.strip()
                seen.append(line)
                # A page that never finishes loading: keep the connection open, say nothing.
                if " /hang" in line:
                    time.sleep(600)
                    return
                body = next((b for path, b in ROUTES if path in line), "").encode()
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def odoo() -> Iterator[FakeOdoo]:
    fake = FakeOdoo()
    yield fake
    fake.server.shutdown()


async def taken(work: object, timeout: float) -> object:
    """`work` finished within `timeout`; skipped when Chromium cannot start here."""
    try:
        return await asyncio.wait_for(work, timeout)  # type: ignore[arg-type]
    except ToolError as error:
        if "Could not start Chrome" in str(error):
            pytest.skip(f"Chromium is not available: {error_text(error)}")
        raise


def png_size(png: bytes) -> tuple[int, int]:
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


WINDOW = Viewport(1000, 700)


def shot(page: str, out: Path, viewport: Viewport = WINDOW, **more: object) -> Shot:
    return Shot(page=page, out=out, viewport=viewport, **more)  # type: ignore[arg-type]


def find(elements: Sequence[Element], kind: str, name: str) -> Element:
    found = next((e for e in elements if e.kind.value == kind and e.name == name), None)
    assert found is not None, f"no {kind} {name} in {elements}"
    return found


async def test_logs_in_waits_for_the_view_and_saves_a_png(odoo: FakeOdoo, tmp_path: Path) -> None:
    file = tmp_path / "sales.png"
    await taken(screenshot(odoo.url, "/odoo/sales", Viewport(1000, 700), file), 60)

    png = file.read_bytes()
    assert png[1:4] == b"PNG"
    # Full width, cropped under the page's content.
    w, h = png_size(png)
    assert w == 1000 and 200 < h <= 700, f"{w}x{h}"
    assert any(r.startswith("GET /web/login?redirect=%2Fodoo%2Fsales") for r in odoo.seen), (
        odoo.seen
    )
    assert any("login=admin" in r and "password=admin" in r for r in odoo.seen), odoo.seen


@pytest.mark.parametrize(
    "page", ["https://example.com", "//example.com/x", "javascript:alert(1)", "odoo/sales"]
)
async def test_only_paths_on_the_local_odoo_are_allowed(page: str, tmp_path: Path) -> None:
    with pytest.raises(ToolError):
        await screenshot("http://127.0.0.1:1", page, Viewport(), tmp_path / "x.png")


async def test_a_batch_uses_one_browser_logs_in_once_and_maps_what_is_on_screen(
    odoo: FakeOdoo, tmp_path: Path
) -> None:
    started = time.monotonic()
    maps: list[Capture] = await taken(  # type: ignore[assignment]
        screenshots(
            odoo.url,
            [shot("/form", tmp_path / "form.png"), shot("/report/html/x", tmp_path / "report.png")],
        ),
        90,
    )
    # A report page is taken as soon as it is loaded, not after the 45 s wait for an Odoo
    # view that never comes.
    assert time.monotonic() - started < 40

    for name in ["form.png", "report.png"]:
        w, h = png_size((tmp_path / name).read_bytes())
        assert w == 1000 and 200 < h <= 700, f"{name}: {w}x{h}"
    logins = [r for r in odoo.seen if "login=admin" in r]
    assert len(logins) == 1, f"logged in once for the batch: {odoo.seen}"

    form = maps[0].map
    field = find(form, "field", "validity_date")
    assert (field.x, field.y, field.h) == (590.0, 236.0, 24.0)
    assert field.w < 295.0, "as wide as its value, not its empty room"
    assert field.text == "Dec 17"
    label = find(form, "label", "validity_date")
    assert (label.x, label.y) == (470.0, 240.0)
    assert label.text == "Expiration"
    assert find(form, "button", "action_confirm").text == "Confirm"
    assert find(form, "column", "product_id").text == "Product"
    assert all(e.name != "hidden_one" for e in form), "hidden elements are left out"

    # A report has no fields: its visible texts are mapped instead.
    report = maps[1].map
    heading = next((e for e in report if e.text == "Quotation # S00003"), None)
    assert heading is not None, report
    assert (heading.kind.value, heading.x, heading.y) == ("text", 60.0, 500.0)


async def test_a_page_that_never_loads_fails_instead_of_hanging(
    odoo: FakeOdoo, tmp_path: Path
) -> None:
    started = time.monotonic()
    with pytest.raises(ToolError) as raised:
        await taken(
            screenshots(
                odoo.url,
                [
                    shot("/form", tmp_path / "a.png", Viewport()),
                    shot("/hang", tmp_path / "b.png", Viewport()),
                ],
            ),
            120,
        )
    assert "/hang" in error_text(raised.value)
    assert time.monotonic() - started < 60


async def test_a_dialog_on_the_page_does_not_block_the_screenshots(
    odoo: FakeOdoo, tmp_path: Path
) -> None:
    await taken(
        screenshots(
            odoo.url,
            [
                shot("/alert", tmp_path / "a.png", Viewport()),
                shot("/form", tmp_path / "b.png", Viewport()),
            ],
        ),
        60,
    )
    assert (tmp_path / "b.png").is_file()


async def test_the_chatter_is_hidden_when_asked(odoo: FakeOdoo, tmp_path: Path) -> None:
    maps: list[Capture] = await taken(  # type: ignore[assignment]
        screenshots(
            odoo.url,
            [
                shot("/chatter", tmp_path / "with.png"),
                shot("/chatter", tmp_path / "without.png", hide_chatter=True),
            ],
        ),
        90,
    )

    def has(i: int, kind: str) -> bool:
        return any(e.kind.value == kind for e in maps[i].map)

    assert has(0, "activity") and has(0, "field")
    assert not has(1, "activity") and has(1, "field"), maps[1]


async def test_the_tab_holding_a_wanted_field_is_opened_and_a_missing_click_is_only_reported(
    odoo: FakeOdoo, tmp_path: Path
) -> None:
    tabs = shot(
        "/tabs",
        tmp_path / "tabs.png",
        scenario=ShotScenario(clicks=("Other Info",)),
        # One wanted field is on the form already, the other in a closed tab.
        want=("partner_id", "x_approved_by"),
    )
    maps: list[Capture] = await taken(screenshots(odoo.url, [tabs]), 90)  # type: ignore[assignment]
    assert any(e.name == "x_approved_by" for e in maps[0].map), maps[0]
    assert any("Other Info" in str(p) for p in maps[0].problems), maps[0].problems


async def test_the_tab_with_most_of_the_wanted_fields_is_opened_on_every_page(
    odoo: FakeOdoo, tmp_path: Path
) -> None:
    pages = [
        shot("/same_names", tmp_path / f"{i}.png", want=("x_amount", "x_remaining"))
        for i in range(6)
    ]
    maps: list[Capture] = await taken(screenshots(odoo.url, pages), 90)  # type: ignore[assignment]
    assert all(any(e.name == "x_remaining" for e in m.map) for m in maps), maps


async def test_a_smart_button_is_clicked_by_its_name_without_its_count(
    odoo: FakeOdoo, tmp_path: Path
) -> None:
    bills = shot(
        "/same_names", tmp_path / "bills.png", scenario=ShotScenario(clicks=("Vendor Bills",))
    )
    maps: list[Capture] = await taken(screenshots(odoo.url, [bills]), 90)  # type: ignore[assignment]
    assert not maps[0].problems
    assert find(maps[0].map, "button", "clicked")


async def test_the_undo_runs_after_a_failed_or_timed_out_capture() -> None:
    async def failed() -> None:
        raise ToolError("page did not load")

    async def undo() -> bool:
        return True

    result, undone = await undo_after(failed(), undo())
    assert isinstance(result, Exception)
    assert undone

    slow = asyncio.wait_for(asyncio.Event().wait(), 0.01)
    result, undone = await undo_after(slow, undo())
    assert isinstance(result, Exception)
    assert undone


def at(y: float, h: float) -> Element:
    return Element(Kind.FIELD, "", "", 0.0, y, 10.0, h)


def test_the_page_script_names_every_kind_as_python_reads_it() -> None:
    js = elements_js()
    assert "__KINDS__" not in js
    for kind in KINDS:
        assert f'"{kind.value}":"{kind.value}"' in js, kind
        assert Kind.named(json.loads(f'"{kind.value}"')) is kind


def test_a_short_page_is_cropped_under_its_content() -> None:
    assert content_height([at(100.0, 20.0), at(400.0, 40.0)], 900) == 500.0
    assert content_height([at(10.0, 10.0)], 900) == 300.0, "at least a third"
    assert content_height([at(880.0, 40.0)], 900) == 900.0, "at most the window"
    assert content_height([], 900) == 900.0, "nothing known: all of it"


async def test_a_tab_s_wide_table_is_taken_whole(odoo: FakeOdoo, tmp_path: Path) -> None:
    out = tmp_path / "lines.png"
    [capture] = await taken(  # type: ignore[misc]
        screenshots(odoo.url, [shot("/wide", out, tab="Lines")]), 60
    )
    width, _ = png_size(out.read_bytes())
    last = find(capture.map, "column", "x_8")
    assert last.x + last.w <= width
    assert width > WINDOW.width, "wider than the window: nothing is cut off"
    assert await _is_painted(out, last)


async def _is_painted(png: Path, area: Element) -> bool:
    """Whether the picture shows the column's red there, not an empty page."""
    data = base64.b64encode(png.read_bytes()).decode()
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome")
        page = await browser.new_page()
        pixel = await page.evaluate(
            """async ([data, x, y]) => {
              const image = new Image(); image.src = 'data:image/png;base64,' + data;
              await image.decode();
              const c = document.createElement('canvas'); c.width = image.width; c.height = image.height;
              const g = c.getContext('2d'); g.drawImage(image, 0, 0);
              return [...g.getImageData(x, y, 1, 1).data]; }""",
            [data, area.x + area.w - 5, area.y + 3],
        )
        await browser.close()
    return pixel[0] > 150 and pixel[1] < 60
