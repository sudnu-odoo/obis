"""The results of a spreadsheet's formulas, from the engine the side panel shows it with:
the app's own page, opened in a browser without a window."""

import base64
import mimetypes
from pathlib import Path

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Route, async_playwright

from obis import paths
from obis.spreadsheet import CellEdit

from .browser import launch
from .errors import ToolError
from .shots import Viewport

_SITE = "http://calculate.obis.invalid"
"""An address that exists nowhere: every file of it is answered from the app's folder."""
_TIMEOUT_MS = 60_000


async def calculate(contents: bytes) -> list[CellEdit]:
    """What every formula of an .xlsx file gives."""
    ui = paths.ui_dir().resolve()

    async def answer(route: Route) -> None:
        file = (ui / route.request.url.removeprefix(f"{_SITE}/")).resolve()
        if file.is_relative_to(ui) and file.is_file():
            await route.fulfill(path=file, content_type=_content_type(file))
        else:
            await route.abort()

    async with async_playwright() as pw:
        browser = await launch(pw, Viewport(width=800, height=600))
        try:
            page = await browser.new_page()
            page.set_default_timeout(_TIMEOUT_MS)
            await page.route("**/*", answer)
            await page.goto(f"{_SITE}/calculate.html")
            await page.wait_for_function("() => window.calculate")
            found = await page.evaluate(
                "(file) => window.calculate(file)", base64.b64encode(contents).decode()
            )
        except PlaywrightError as error:
            raise ToolError("The spreadsheet could not be calculated.") from error
        finally:
            await browser.close()
    return [CellEdit.model_validate(cell) for cell in found]


def _content_type(file: Path) -> str:
    return mimetypes.guess_type(file.name)[0] or "application/octet-stream"
