# ruff: noqa: E501
"""What a scenario shows on an open page only for its picture, in a real browser."""

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from playwright.async_api import Page, async_playwright

from obis.mcp import scenario
from obis.mcp.page_scripts import elements_js
from obis.mcp.plan.schema import Screen

ORDER = """<html><body style="margin:0">
<div class="o_statusbar_status" style="display:flex;flex-direction:row-reverse;width:400px">
<button class="o_arrow_button" data-value="sale">Sales Order</button>
<button class="o_arrow_button o_arrow_button_current" data-value="draft">Quotation</button></div>
<button name="preview">Preview</button>
<div class="o_field_widget" name="partner_id" style="width:200px;height:24px"><input value="Azure"></div>
<div class="o_field_widget" name="total" style="width:200px;height:24px"><span>10</span></div>
<div class="o_field_widget" name="checked" style="width:200px;height:24px"><input type="checkbox"></div>
<table>
<tr class="o_data_row"><td class="o_list_record_selector"><input type="checkbox"></td><td name="discount">0</td><td>S001</td></tr>
<tr class="o_data_row"><td class="o_list_record_selector"><input type="checkbox"></td><td name="discount">0</td><td>S002</td></tr>
<tr class="o_data_row"><td class="o_list_record_selector"><input type="checkbox"></td><td name="discount">0</td><td>S003</td></tr>
</table></body></html>"""


@pytest.fixture
async def page() -> AsyncIterator[Page]:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome")
        tab = await browser.new_page()
        await tab.set_content(ORDER)
        yield tab
        await browser.close()


async def show(page: Page, values: dict[str, str] | None = None, **wanted: Any) -> list[str]:
    """Play the scenario on the page; the problems told."""
    screen = Screen.model_validate(
        {"name": "s", "page": "/odoo/sales/1", "model": "sale.order", "scenario": wanted}
    )
    shot = scenario.for_screen(screen, values or {})
    assert shot is not None
    problems: list[str] = []
    for script in (shot.arrange, shot.dress):
        if script is not None:
            problems += json.loads(await page.evaluate(script))
    return problems


async def items(page: Page) -> list[str]:
    seen = json.loads(await page.evaluate(elements_js()))
    return [e["text"] for e in seen if e["kind"] == "item"]


async def test_example_values_are_typed_over_fields_and_table_rows(page: Page) -> None:
    told = await show(
        page,
        {"partner_id": "Ready Mat", "checked": "Yes"},
        fill={"total": "85", "discount": "15 | 5"},
    )
    assert told == []
    assert await page.input_value("[name=partner_id] input") == "Ready Mat"
    assert await page.is_checked("[name=checked] input")
    assert await page.inner_text("[name=total]") == "85"
    assert await page.locator("td[name=discount]").all_inner_texts() == ["15", "5", "0"]


async def test_new_statuses_take_the_place_of_the_status_bar_in_reading_order(page: Page) -> None:
    await show(
        page, status={"steps": ["Quotation", "To Approve", "Approved"], "current": "To Approve"}
    )
    seen = json.loads(await page.evaluate(elements_js()))
    steps = sorted((e for e in seen if e["kind"] == "status"), key=lambda e: e["x"])
    assert [e["name"] for e in steps] == ["quotation", "to_approve", "approved"]
    assert await page.inner_text(".o_arrow_button_current") == "To Approve"


async def test_an_opened_list_offers_and_crosses_out_its_choices(page: Page) -> None:
    await show(page, dropdown={"field": "partner_id", "choices": ["Unit A"], "blocked": ["Unit B"]})
    assert await items(page) == ["Unit A", "Unit B"]


async def test_rows_are_ticked_and_crossed_out_and_buttons_hidden(page: Page) -> None:
    told = await show(page, select=2, crossed=["S002"], hide=["Preview"])
    assert told == []
    ticks = page.locator(".o_list_record_selector input")
    assert [await ticks.nth(i).is_checked() for i in range(3)] == [True, True, False]
    assert [text.split()[-1] for text in await items(page)] == ["S002"]
    assert not await page.is_visible("[name=preview]")


async def test_what_is_not_on_the_page_is_told(page: Page) -> None:
    told = await show(
        page, view="pivot", fill={"margin": "3"}, crossed=["S999"], dropdown={"field": "unit"}
    )
    assert len(told) == 4
    assert all(any(name in t for t in told) for name in ("pivot", "margin", "S999", "unit"))


def test_a_screen_with_nothing_to_stage_has_no_scenario() -> None:
    screen = Screen(name="s", page="/odoo/sales/1")
    assert scenario.for_screen(screen, {}) is None


def test_the_steps_run_on_the_real_page_of_an_example_record() -> None:
    screen = Screen.model_validate(
        {
            "name": "s",
            "page": "model:x_visit/1",
            "model": "x_visit",
            "scenario": {"steps": [{"do": "write", "values": {"x_state": "Approved"}}]},
        }
    )
    shot = scenario.for_screen(screen, {})
    assert shot is not None
    assert shot.setup is not None
    script = scenario.on_page(shot.setup, "/web#action=5&model=x_visit&id=42")
    assert "id = 42" in script
    assert "model:x_visit/1" not in script


async def test_a_new_total_is_made_like_an_existing_one_and_placed_after_it(page: Page) -> None:
    await page.set_content(
        "<div><div class='total'><b>$ 10</b><span>To Pay</span></div>"
        "<div class='total'><b>$ 0</b><span>Paid</span></div></div>"
    )
    told = await show(
        page,
        added=[
            {"like": "To Pay", "text": "In Review", "value": "$ 750"},
            {"like": "To Pay", "text": "Settled"},
            {"like": "Nowhere", "text": "Lost"},
        ],
    )
    labels = await page.locator(".total span").all_inner_texts()
    assert labels == ["To Pay", "In Review", "Settled", "Paid"]
    assert await page.locator(".total b").nth(1).inner_text() == "$ 750"
    assert [t for t in told if "Nowhere" in t] == told != []


async def test_a_value_kept_from_an_earlier_picture_is_shown_where_the_page_has_it(
    page: Page,
) -> None:
    screen = Screen(name="s", page="/odoo/sales/1", model="sale.order")
    shot = scenario.for_screen(screen, {}, {"partner_id": "Ready Mat", "gone": "x"})
    assert shot is not None
    assert shot.dress is not None
    assert json.loads(await page.evaluate(shot.dress)) == []
    assert await page.input_value("[name=partner_id] input") == "Ready Mat"


async def test_what_a_pop_up_covers_is_not_on_the_picture(page: Page) -> None:
    await page.set_content(
        "<div class='o_field_widget' name='behind' style='width:200px;height:30px'>A</div>"
        "<div class='o_field_widget' name='beside' style='margin-top:300px;width:200px;"
        "height:30px'>B</div><div class='modal show'><div class='modal-content' style='position:"
        "fixed;top:0;left:0;width:400px;height:200px;background:#fff'>"
        "<div class='o_field_widget' name='inside'>C</div></div></div>"
    )
    seen = json.loads(await page.evaluate(elements_js()))
    assert {e["name"] for e in seen if e["kind"] == "field"} == {"inside", "beside"}


CARDS = """<html><body>
<article class="product"><span>Bagel</span></article><article class="product"><span>Rye Bread</span></article>
</body></html>"""


async def test_a_card_keeps_its_name_above_the_small_text_added(page: Page) -> None:
    await page.set_content(CARDS)
    assert await show(page, changed=[{"what": "Bagel", "below": "Stock: 12"}]) == []
    assert await page.inner_text("article >> nth=0") == "Bagel\nStock: 12"
    assert await items(page) == ["Stock: 12"]


async def test_a_whole_card_is_greyed_out_by_the_text_on_it(page: Page) -> None:
    await page.set_content(CARDS)
    grey = {"what": "whole:Rye Bread", "style": "opacity: 0.4"}
    assert await show(page, changed=[grey]) == []
    looks = "(cards) => cards.map((e) => getComputedStyle(e).opacity)"
    assert await page.eval_on_selector_all("article", looks) == ["1", "0.4"]
