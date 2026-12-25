# ruff: noqa: E501
"""What a click of a scenario lands on, in a real browser."""

from collections.abc import AsyncIterator

import pytest
from playwright.async_api import Page, async_playwright

from obis.mcp import clicks

LINES = """<html><body><table class="o_field_x2many_list">
<tr class="o_data_row"><td name="product_and_description">Desk</td><td name="qty">1</td></tr>
<tr><td class="o_field_x2many_list_row_add"><a href="#">Add Line</a><a href="#">Add Note</a></td></tr>
</table></body></html>"""
OPENED = """<ul class="o-autocomplete--dropdown-menu"><li class="o-autocomplete--dropdown-item">Search more...</li></ul>"""


@pytest.fixture
async def page() -> AsyncIterator[Page]:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome")
        tab = await browser.new_page()
        await tab.set_content(LINES)
        yield tab
        await browser.close()


async def marked(page: Page) -> str:
    return await page.inner_text(f"[{clicks.TARGET}]")


async def test_the_link_adding_a_line_is_found_whatever_its_wording(page: Page) -> None:
    assert await page.evaluate(clicks.find_script("Add a product")) == "ok"
    assert await marked(page) == "Add Line"


async def test_the_product_of_a_line_is_found_in_a_column_shared_with_its_description(
    page: Page,
) -> None:
    assert await page.evaluate(clicks.find_script("product_template_id")) == "ok"
    assert await marked(page) == "Desk"


async def test_a_choice_of_an_opened_list_is_told_apart(page: Page) -> None:
    await page.set_content(OPENED)
    assert await page.evaluate(clicks.find_script("Search more...")) == "chosen"


async def test_what_is_not_there_answers_what_is(page: Page) -> None:
    assert "Add Note" in await page.evaluate(clicks.find_script("Approve"))
