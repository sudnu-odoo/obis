"""Screenshots of a local Odoo with headless Chromium (Playwright), logged in as admin."""

import asyncio
import contextlib
import json
import shutil
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from playwright.async_api import Browser, Dialog, Page, async_playwright
from playwright.async_api import Error as PlaywrightError

from . import scenario
from .errors import ToolError
from .page_scripts import HIDE_CHATTER_JS, LOGIN_JS, READY_JS, elements_js, open_tab_js
from .shots import (
    Capture,
    Element,
    OtherProblem,
    PopupFailed,
    Prepare,
    Shot,
    ShotProblem,
    Viewport,
    content_height,
    elements_from_json,
    same_places,
)

# Longest wait for Odoo to finish drawing a view; after that the page is taken as is.
RENDER_TIMEOUT = 45.0
# Longest time for one page from opening it to its PNG; more means it is stuck.
PAGE_TIMEOUT = 90.0
# Removing a scenario's copy after a page that hung must not hang too.
UNDO_TIMEOUT = 30.0
# Extra time for animations and late images once Odoo looks ready.
SETTLE = 0.6
# How long one navigation may take, like chromiumoxide's request timeout.
NAVIGATION_TIMEOUT_MS = 30_000
# Browsers people have, by the name Playwright finds them under on every system.
BROWSER_CHANNELS = ("chrome", "msedge")
CHROMIUM_PROGRAMS = ("chromium", "chromium-browser")


async def screenshot(base_url: str, page: str, viewport: Viewport, out: Path) -> None:
    """Open `page` (a path like `/odoo/sales`) on the Odoo at `base_url`, log in as
    admin/admin if asked to, wait for the view to render and save a PNG to `out`."""
    await screenshots(base_url, [Shot(page=page, out=out, viewport=viewport)])


async def screenshots(base_url: str, shots: Sequence[Shot]) -> list[Capture]:
    """Capture several pages with one browser, logged in once, and map what is on each:
    returns, per shot, the positions of its fields, labels, buttons and so on."""
    return await screenshots_prepared(base_url, shots, None)


async def screenshots_prepared(
    base_url: str, shots: Sequence[Shot], prepare: Prepare | None
) -> list[Capture]:
    """Like `screenshots`, with the database prepared first and restored after."""
    for shot in shots:
        _ensure_local_path(shot.page, prepare is not None)
    if not shots:
        return []
    async with async_playwright() as pw:
        browser = await _launch(pw, shots[0].viewport)
        try:
            return await _capture_all(browser, base_url, shots, prepare)
        finally:
            await browser.close()


async def undo_after[T, U](capture: Awaitable[T], undo: Awaitable[U]) -> tuple[T | Exception, U]:
    """Run `capture`, then `undo` whatever its outcome: a scenario's record copy must not
    stay in the database because the page failed or timed out. A failed capture comes
    back as its exception."""
    result: T | Exception
    try:
        result = await capture
    except Exception as error:
        result = error
    return result, await undo


def _ensure_local_path(page: str, prepared: bool) -> None:
    placeholder = prepared and page.startswith("model:")
    if not (placeholder or (page.startswith("/") and not page.startswith("//"))):
        raise ToolError("Give a path on the local Odoo starting with /, like /odoo/sales.")


async def _launch(pw: Any, viewport: Viewport) -> Browser:
    """The first browser that starts: Playwright's own when it was downloaded, else the
    Chrome, Edge or Chromium already on this computer."""
    installed = [path for name in CHROMIUM_PROGRAMS if (path := shutil.which(name))]
    choices: list[dict[str, str]] = [
        {},
        *({"channel": channel} for channel in BROWSER_CHANNELS),
        *({"executable_path": path} for path in installed),
    ]
    for choice in choices:
        with contextlib.suppress(PlaywrightError):
            return await pw.chromium.launch(
                headless=True,
                args=["--hide-scrollbars", f"--window-size={viewport.width},{viewport.height}"],
                **choice,
            )
    raise ToolError(
        "Could not start Chrome to take the screenshots. Tell the user to install Google "
        "Chrome on this computer, then ask again."
    )


async def _capture_all(
    browser: Browser, base_url: str, shots: Sequence[Shot], prepare: Prepare | None
) -> list[Capture]:
    context = await browser.new_context(
        viewport={"width": shots[0].viewport.width, "height": shots[0].viewport.height}
    )
    context.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)
    tab = await context.new_page()
    # A dialog (an alert, "leave this page?") blocks the browser until it is answered:
    # answer every one at once, so a page can never hang the screenshots.
    tab.on("dialog", _accept)
    # Log in through the login page once; the session cookie serves every page after.
    first = shots[0].page if shots[0].page.startswith("/") else "/web"
    try:
        await tab.goto(f"{base_url}/web/login?redirect={quote(first, safe='')}")
    except Exception as error:
        raise ToolError("Could not open Odoo in Chrome.") from error
    await _log_in_if_asked(tab)
    if prepare is None:
        return await _capture_each(tab, base_url, shots, {})
    return await _capture_prepared(tab, base_url, shots, prepare)


async def _accept(dialog: Dialog) -> None:
    with contextlib.suppress(Exception):
        await dialog.accept()


async def _capture_prepared(
    tab: Page, base_url: str, shots: Sequence[Shot], prepare: Prepare
) -> list[Capture]:
    await _wait_until_drawn(tab)
    try:
        answer = _as_str(await _evaluate_settled(tab, prepare.setup))
    except Exception as error:
        raise ToolError("Could not prepare the prototype on the database.") from error
    parsed = _parse_object(answer)
    try:
        refused = parsed.get("error")
        if isinstance(refused, str):
            raise ToolError(f"Could not create the prototype: {refused}")
        maps = await _capture_each(tab, base_url, shots, _pages_of(parsed))
    finally:
        # Whatever happened, take the prototype away again.
        undone = await _eval_string(tab, prepare.undo(answer))
    if undone != "[]":
        raise ToolError(
            f"The screenshots were taken but the prototype could not be fully removed: {undone}"
        )
    return maps


def _pages_of(parsed: dict[str, Any]) -> dict[str, str]:
    pages = parsed.get("pages")
    if not isinstance(pages, dict):
        return {}
    return {k: v for k, v in pages.items() if isinstance(v, str)}


async def _capture_each(
    tab: Page, base_url: str, shots: Sequence[Shot], pages: dict[str, str]
) -> list[Capture]:
    return [await _capture_with_undo(tab, base_url, shot, pages) for shot in shots]


async def _capture_with_undo(
    tab: Page, base_url: str, shot: Shot, pages: dict[str, str]
) -> Capture:
    staged = await _within_page_timeout(shot, _stage(tab, shot, pages))
    captured, left = await undo_after(
        _within_page_timeout(shot, _capture_one(tab, base_url, shot, staged)),
        _undo_scenario(tab, shot, staged),
    )
    if isinstance(captured, Exception):
        if left is not None:
            raise ToolError(left) from captured
        raise captured
    if left is not None:
        captured.problems.append(OtherProblem(left))
    return captured


async def _within_page_timeout[T](shot: Shot, work: Awaitable[T]) -> T:
    try:
        return await asyncio.wait_for(work, PAGE_TIMEOUT)
    except TimeoutError:
        raise ToolError(
            f"{shot.page} did not finish loading within {int(PAGE_TIMEOUT)} s: "
            "leave it out or try another page."
        ) from None


async def _undo_scenario(tab: Page, shot: Shot, staged: "_Staged") -> str | None:
    if staged.made is None or shot.scenario is None:
        return None
    script = scenario.undo_script(shot.scenario.model, staged.made)
    try:
        said = await asyncio.wait_for(_eval_string(tab, script), UNDO_TIMEOUT)
    except TimeoutError:
        said = ""
    return scenario.leftover(said, shot.scenario.model)


@dataclass(frozen=True, slots=True)
class _Staged:
    """The page to open for a shot, once its scenario (if any) made its record copy."""

    page: str
    # The scenario script's answer, naming the copy to remove afterwards.
    made: str | None = None
    problem: str | None = None


async def _stage(tab: Page, shot: Shot, pages: dict[str, str]) -> _Staged:
    page = pages.get(shot.page)
    if page is None:
        if shot.page.startswith("model:"):
            raise ToolError(f"{shot.page} is not one of the prototype's new models.")
        page = shot.page
    setup = shot.scenario.setup if shot.scenario else None
    if setup is None:
        return _Staged(page)
    try:
        answer = _as_str(await _evaluate_settled(tab, setup))
    except Exception as error:
        raise ToolError("Could not prepare the record for this screen.") from error
    parsed = _parse_object(answer)
    # A scenario that cannot run does not stop the spec: the screen is taken as it is,
    # and the answer says why.
    problem = None
    refused = parsed.get("error")
    if isinstance(refused, str):
        problem = (
            f"{shot.page}: shown as it is, the scenario could not run ({refused}). Pick a record "
            "in a state that allows it, or leave the scenario out."
        )
    copy = parsed.get("page")
    return _Staged(copy if isinstance(copy, str) else page, answer, problem)


async def _capture_one(tab: Page, base_url: str, shot: Shot, staged: _Staged) -> Capture:
    """Open one page, wait for it, play the scenario's clicks, save its PNG and map what is
    on it."""
    try:
        await tab.set_viewport_size({"width": shot.viewport.width, "height": shot.viewport.height})
    except Exception as error:
        raise ToolError("Could not size the browser window.") from error
    problems: list[ShotProblem] = [OtherProblem(staged.problem)] if staged.problem else []
    try:
        await _open(tab, base_url, staged.page)
    except Exception as error:
        raise ToolError(f"Could not open {shot.page} in Chrome.") from error
    sc = shot.scenario
    if sc and sc.click is not None and not await _click(tab, sc.click):
        problems.append(
            OtherProblem(
                f"{shot.page}: shown without clicking, "
                f'there is no button or tab "{sc.click}" on it.'
            )
        )
    if shot.want:
        await _open_wanted_tab(tab, shot.want)
    if sc and sc.popup is not None:
        opened = await _eval_string(tab, sc.popup)
        if opened == "ok":
            await asyncio.sleep(0.6)
        else:
            problems.append(PopupFailed(shot.page, opened))
    if shot.hide_chatter:
        with contextlib.suppress(Exception):
            await _evaluate_settled(tab, HIDE_CHATTER_JS)
        await asyncio.sleep(0.3)
    return Capture(await _take_settled(tab, shot), problems)


async def _open(tab: Page, base_url: str, page: str) -> None:
    """Go to `page` and wait until Odoo has drawn it, logging in again if asked."""
    # A page with a #part (Settings of one app) on the page already open would be a jump
    # inside it, which never "loads": start from a blank page.
    if "#" in page:
        with contextlib.suppress(Exception):
            await tab.goto("about:blank")
    await tab.goto(f"{base_url}{page}")
    # The session may have expired: then this page is the login form.
    await _log_in_if_asked(tab)
    await _wait_until_drawn(tab)


async def _click(tab: Page, text: str) -> bool:
    """Click the button or tab showing `text`; whether there was one."""
    clicked = await _eval_string(tab, scenario.click_script(text)) == "ok"
    if clicked:
        await asyncio.sleep(0.8)
        await _wait_until_drawn(tab)
    return clicked


async def _open_wanted_tab(tab: Page, want: Sequence[str]) -> None:
    """Open the notebook tab holding the wanted fields, when they are not on the open one."""
    if await _eval_string(tab, open_tab_js(want)) == "opened":
        await asyncio.sleep(0.5)
        await _wait_until_drawn(tab)


async def _take_settled(tab: Page, shot: Shot) -> list[Element]:
    """Save the PNG and map what is on it. Positions are read just before and after the
    screenshot: if the page moved in between (a pop-up still opening, the chatter
    loading), wait and take both again, so outlines land on what the picture shows."""
    found: list[Element] = []
    for attempt in range(3):
        before = await _elements(tab)
        # Only down to the lowest thing on the page: a short list or form leaves no big
        # empty area under it.
        height = content_height(before, shot.viewport.height)
        clip = {"x": 0.0, "y": 0.0, "width": float(shot.viewport.width), "height": height}
        try:
            png = await tab.screenshot(type="png", clip=clip)  # type: ignore[arg-type]
        except Exception as error:
            raise ToolError("Chrome could not take the screenshot.") from error
        try:
            shot.out.write_bytes(png)
        except OSError as error:
            raise ToolError(f"Could not save {shot.out}.") from error
        found = await _elements(tab)
        if same_places(before, found) or attempt == 2:
            break
        await asyncio.sleep(0.7)
        await _wait_until_drawn(tab)
    return found


async def _elements(tab: Page) -> list[Element]:
    try:
        return elements_from_json(await _eval_string(tab, elements_js()))
    except (ValueError, KeyError, TypeError):
        return []


async def _eval_string(tab: Page, js: str) -> str:
    """A script's string answer; empty when it failed or answered something else."""
    try:
        return _as_str(await _evaluate_settled(tab, js))
    except Exception:
        return ""


async def _evaluate_settled(tab: Page, js: str) -> Any:
    """Run a script in the page. While a page is being replaced (a redirect right after it
    loaded), the browser loses the script's context: wait a moment and ask again."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    while True:
        try:
            return await tab.evaluate(js)
        except Exception as error:
            if loop.time() - started >= RENDER_TIMEOUT or "context" not in str(error):
                raise
        await asyncio.sleep(0.2)


async def _log_in_if_asked(tab: Page) -> None:
    # Fill and submit the login form directly: clicking fields depends on layout and fails
    # on Odoo's real login page. The form carries its own CSRF token.
    navigated = asyncio.ensure_future(
        tab.wait_for_event("framenavigated", lambda frame: frame == tab.main_frame)
    )
    try:
        submitted = await _evaluate_settled(tab, LOGIN_JS) is True
        if submitted:
            await navigated
            await tab.wait_for_load_state("load")
    finally:
        navigated.cancel()


async def _wait_until_drawn(tab: Page) -> None:
    loop = asyncio.get_running_loop()
    started = loop.time()
    while loop.time() - started < RENDER_TIMEOUT:
        try:
            if await tab.evaluate(READY_JS) is True:
                break
        except Exception:
            pass
        await asyncio.sleep(0.25)
    await asyncio.sleep(SETTLE)


def _as_str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _parse_object(answer: str) -> dict[str, Any]:
    try:
        parsed = json.loads(answer)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
