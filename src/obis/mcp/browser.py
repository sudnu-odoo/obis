"""Screenshots of a local Odoo with headless Chromium (Playwright), logged in as admin."""

import asyncio
import contextlib
import json
import shutil
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

from playwright.async_api import Browser, Dialog, Page, async_playwright
from playwright.async_api import Error as PlaywrightError

from obis.excalidraw import Rect

from . import clicks, register, scenario
from .errors import ToolError, error_text
from .page_scripts import (
    FORGET_APP_JS,
    HIDE_CHATTER_JS,
    LOGIN_JS,
    NO_ANIMATION_JS,
    PRINTED_BOTTOM_JS,
    READY_JS,
    REPORT_HEIGHT_JS,
    SHOWS_FORM_JS,
    STATUS_FOLDED_JS,
    TABS_BOX_JS,
    WHOLE_TITLES_JS,
    WIDEN_TABLE_JS,
    elements_js,
    look_at_js,
    open_named_tab_js,
    open_tab_js,
    show_app_js,
)
from .shots import (
    Capture,
    ClickFailed,
    Element,
    Kind,
    OtherProblem,
    PopupFailed,
    Prepare,
    Shot,
    ShotProblem,
    ShotScenario,
    Viewport,
    content,
    content_height,
    elements_from_json,
    same_places,
    seen_in,
)

# How far down a page a picture goes to reach what its notes are about.
MAX_REACH = 2600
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
# The widest window for a tab's table.
MAX_TABLE_WIDTH = 3840
# A form is widened by this much at a time until its status bar shows every step.
STATUS_ROOM = 240
MAX_FORM_WIDTH = 2160
# Pages taken at the same time; more gains little, one Odoo serves them all.
PARALLEL_PAGES = 4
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
    captures = await screenshots_prepared(base_url, shots, None)
    for failed in (c.failed for c in captures if c.failed):
        raise ToolError(failed)
    return captures


async def screenshots_prepared(
    base_url: str, shots: Sequence[Shot], prepare: Prepare | None
) -> list[Capture]:
    """Like `screenshots`, with the database prepared first and restored after. A page that
    fails says so in its capture: the others of the batch are not lost with it."""
    for shot in shots:
        _ensure_local_path(shot.page, prepare is not None)
    if not shots:
        return []
    async with async_playwright() as pw:
        browser = await launch(pw, shots[0].viewport)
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


async def launch(pw: Any, viewport: Viewport) -> Browser:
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
    # A dialog (an alert, "leave this page?") blocks the browser until it is answered:
    # answer every one at once, so a page can never hang the screenshots.
    context.on("dialog", _accept)
    # Nothing fades in: a tab or pop-up still opening would be pale on the picture.
    await context.add_init_script(NO_ANIMATION_JS)
    tab = await context.new_page()
    # Log in through the login page once; the session cookie serves every page after.
    first = shots[0].page if shots[0].page.startswith("/") else "/web"
    try:
        await tab.goto(f"{base_url}/web/login?redirect={quote(first, safe='')}")
    except Exception as error:
        raise ToolError("Could not open Odoo in Chrome.") from error
    await _log_in_if_asked(tab)
    if prepare is None:
        return await _capture_with_registers(tab, base_url, shots, {})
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
        maps = await _capture_with_registers(tab, base_url, shots, _pages_of(parsed))
        maps[0].problems.extend(OtherProblem(told) for told in _problems_of(parsed))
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


def _problems_of(parsed: dict[str, Any]) -> list[str]:
    problems = parsed.get("problems")
    return [p for p in problems if isinstance(p, str)] if isinstance(problems, list) else []


async def _capture_with_registers(
    tab: Page, base_url: str, shots: Sequence[Shot], pages: dict[str, str]
) -> list[Capture]:
    """The shots, those of an open cash register once it is open; it is closed after."""
    needed = register.to_open(shot.page for shot in shots)
    if not needed:
        return await _capture_each(tab, base_url, shots, pages)
    closed = [i for i, shot in enumerate(shots) if register.shows_login(shot.page)]
    others = [i for i in range(len(shots)) if i not in closed]
    done = dict(
        zip(
            closed,
            await _capture_each(tab, base_url, [shots[i] for i in closed], pages),
            strict=True,
        )
    )
    opened = await _eval_string(tab, register.open_script(needed))
    try:
        taken = await _capture_each(tab, base_url, [shots[i] for i in others], pages)
    finally:
        await _eval_string(tab, register.close_script(opened))
    done.update(zip(others, taken, strict=True))
    return [done[i] for i in range(len(shots))]


async def _capture_each(
    logged_in: Page, base_url: str, shots: Sequence[Shot], pages: dict[str, str]
) -> list[Capture]:
    """Capture the shots, some at a time, each in a browser tab of its own; those of cash
    registers one after the other in one tab: a register is open in one tab only."""
    desk = _Desk(logged_in, pages, asyncio.Lock())
    free: asyncio.Queue[Page] = asyncio.Queue()
    for _ in range(min(PARALLEL_PAGES, len(shots))):
        free.put_nowait(await logged_in.context.new_page())
    done: dict[int, Capture | BaseException] = {}

    async def capture(group: Sequence[int]) -> None:
        tab = await free.get()
        try:
            for i in group:
                try:
                    done[i] = await _capture_with_undo(desk, tab, base_url, shots[i])
                except Exception as error:
                    done[i] = error
        finally:
            free.put_nowait(tab)

    at_register = [i for i, s in enumerate(shots) if register.register_of(s.page) is not None]
    others = [i for i in range(len(shots)) if i not in at_register]
    # Every shot ends, with its record removed. Those making a copy of a record come last:
    # it would be one row too many in the others' lists.
    plain = [[i] for i in others if not _makes_copy(shots[i])]
    copying = [[i] for i in others if _makes_copy(shots[i])]
    for turn in ([at_register, *plain], copying):
        await asyncio.gather(*(capture(group) for group in turn if group))
    for tab in [free.get_nowait() for _ in range(free.qsize())]:
        await tab.close()
    return [_capture_or_failure(done[i]) for i in range(len(shots))]


def _capture_or_failure(result: Capture | BaseException) -> Capture:
    if isinstance(result, Capture):
        return result
    if isinstance(result, ToolError):
        return Capture(failed=error_text(result))
    raise result


def _makes_copy(shot: Shot) -> bool:
    return shot.scenario is not None and shot.scenario.setup is not None


@dataclass(frozen=True, slots=True)
class _Desk:
    """The logged-in tab that makes and removes the scenarios' records, one at a time: two
    copies of one record made together could block each other."""

    tab: Page
    pages: dict[str, str]
    busy: asyncio.Lock

    async def stage(self, shot: Shot) -> "_Staged":
        async with self.busy:
            return await _within_page_timeout(shot, _stage(self.tab, shot, self.pages))

    async def undo(self, shot: Shot, staged: "_Staged") -> str | None:
        async with self.busy:
            return await _undo_scenario(self.tab, shot, staged)


async def _capture_with_undo(desk: _Desk, tab: Page, base_url: str, shot: Shot) -> Capture:
    staged = await desk.stage(shot)
    captured, left = await undo_after(
        _within_page_timeout(shot, _capture_one(tab, base_url, shot, staged)),
        desk.undo(shot, staged),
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
        answer = _as_str(await _evaluate_settled(tab, scenario.on_page(setup, page)))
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
    asked = parsed.get("asked")
    if isinstance(asked, list) and asked:
        problem = (
            f"{shot.page}: {', '.join(map(str, asked))} asks a question that was not answered, so "
            "the record is still in the status before it: show the new one with the scenario's "
            "`status` and `fill`."
        )
    changed = parsed.get("changed")
    if isinstance(changed, list) and changed:
        problem = (
            f"{shot.page}: Odoo replaced the prices {', '.join(map(str, changed))} by its own, "
            "so this screen shows other amounts than the plan."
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
        await _ensure_record(tab, base_url, shot, staged.page)
    except Exception as error:
        raise ToolError(f"Could not open {shot.page} in Chrome.") from error
    await _enter_app(tab, shot)
    sc = shot.scenario
    if sc is not None:
        problems += await _arrange(tab, shot, sc)
    if shot.tab is not None:
        there_are = await _open_named_tab(tab, shot.tab)
        if there_are is not None:
            problems.append(
                OtherProblem(f'{shot.page}: no tab is called "{shot.tab}". There are: {there_are}.')
            )
    elif shot.want:
        await _open_wanted_tab(tab, shot.want)
    if sc and sc.popup is not None:
        problems += await _pop_up(tab, shot, sc.popup)
    if shot.hide_chatter:
        with contextlib.suppress(Exception):
            await _evaluate_settled(tab, HIDE_CHATTER_JS)
        await asyncio.sleep(0.3)
    shot = await _show_whole_titles(tab, shot)
    if shot.tab is None:
        shot = await _unfold_status(tab, shot)
    if shot.look_at:
        shot = await _reach_down(tab, shot)
    if sc and sc.dress is not None:
        problems += await _play(tab, shot, sc.dress)
    shot = await _show_whole_report(tab, shot)
    capture = Capture(await _take_settled(tab, shot), problems)
    await _eval_string(tab, clicks.FORGET_CHANGES_JS)
    return capture


async def _enter_app(tab: Page, shot: Shot) -> None:
    """Past the first page of an open cash register; elsewhere, the menu of the model's app."""
    if register.register_of(shot.page) is not None:
        if not register.shows_login(shot.page):
            await _eval_string(tab, register.ENTER_JS)
            await _wait_until_drawn(tab)
    elif shot.model:
        await _eval_string(tab, show_app_js(shot.model))


async def _arrange(tab: Page, shot: Shot, sc: ShotScenario) -> list[ShotProblem]:
    """The view chosen, rows ticked and a button clicked; what could not be done."""
    problems: list[ShotProblem] = []
    if sc.arrange is not None:
        problems += await _play(tab, shot, sc.arrange)
        await _wait_until_drawn(tab)
    for i, text in enumerate(sc.clicks):
        others = await _click(tab, text)
        if others is not None:
            seen = f'shown after clicking "{sc.clicks[i - 1]}"' if i else "shown without clicking"
            problems.append(
                ClickFailed(
                    f'{shot.page}: {seen}, there is nothing called "{text}" on it to click. '
                    f"There are: {others}."
                )
            )
            break
    return problems


async def _pop_up(tab: Page, shot: Shot, script: str) -> list[ShotProblem]:
    """The scenario's pop-up opened; why, when it could not be."""
    opened = await _eval_string(tab, script)
    if opened != "ok":
        return [PopupFailed(shot.page, opened)]
    await asyncio.sleep(0.6)
    return []


async def _play(tab: Page, shot: Shot, script: str) -> list[ShotProblem]:
    """Run a script of `dress`; what it could not show."""
    try:
        told = json.loads(await _eval_string(tab, script))
    except ValueError:
        told = ["part of its scenario could not be shown"]
    return [OtherProblem(f"{shot.page}: {problem}.") for problem in told]


async def _open(tab: Page, base_url: str, page: str) -> None:
    """Go to `page` and wait until Odoo has drawn it, logging in again if asked."""
    # A page with a #part (Settings of one app) on the page already open would be a jump
    # inside it, which never "loads": start from a blank page.
    if "#" in page:
        with contextlib.suppress(Exception):
            await tab.goto("about:blank")
    with contextlib.suppress(Exception):
        await tab.evaluate(FORGET_APP_JS)
    await tab.goto(f"{base_url}{page}")
    # The session may have expired: then this page is the login form.
    await _log_in_if_asked(tab)
    await _wait_until_drawn(tab)


async def _ensure_record(tab: Page, base_url: str, shot: Shot, page: str) -> None:
    """Some paths open a list whatever record they end with ("/odoo/accounts/5"): the
    record is then opened by its model."""
    record = scenario.record_id(page)
    if record is None or not shot.model or not page.startswith("/odoo/"):
        return
    if await tab.evaluate(SHOWS_FORM_JS) is True or shot.model == "res.config.settings":
        return
    await _open(tab, base_url, f"/web#id={record}&model={shot.model}&view_type=form")


async def _click(tab: Page, text: str) -> str | None:
    """Click what shows `text`, opening its list when it is a field with one; what there is
    to click when nothing does."""
    answer = await _eval_string(tab, clicks.find_script(text))
    if answer not in ("ok", "chosen"):
        return answer or "none"
    await _press(tab)
    # After a choice the field keeps the focus: its list would open again over what follows.
    if answer == "ok" and await _eval_string(tab, clicks.OPEN_LIST_JS) == "ok":
        await _press(tab)
    return None


async def _press(tab: Page) -> None:
    """A real click on the marked element: some only listen to the mouse. What something
    else covers is clicked by script."""
    target = tab.locator(f"[{clicks.TARGET}]").first
    try:
        await target.click(timeout=2000)
    except PlaywrightError:
        with contextlib.suppress(PlaywrightError):
            await target.evaluate("(e) => e.click()", timeout=1000)
    with contextlib.suppress(PlaywrightError):
        await tab.evaluate(clicks.UNMARK_JS)
    await asyncio.sleep(0.4)
    await _wait_until_drawn(tab)


async def _open_wanted_tab(tab: Page, want: Sequence[str]) -> None:
    """Open the notebook tab holding the wanted fields, when they are not on the open one."""
    if await _eval_string(tab, open_tab_js(want)) == "opened":
        await asyncio.sleep(0.5)
        await _wait_until_drawn(tab)


async def _open_named_tab(tab: Page, label: str) -> str | None:
    """Open the form's tab called `label`; the ones there are when none is."""
    answer = await _eval_string(tab, open_named_tab_js(label))
    if answer != "opened":
        return answer or "none"
    await asyncio.sleep(0.3)
    await _wait_until_drawn(tab)
    return None


async def _reach_down(tab: Page, shot: Shot) -> Shot:
    """The shot with a window tall enough for what the notes are about."""
    lowest = await _eval_string(tab, look_at_js(shot.look_at))
    room = shot.scenario.room if shot.scenario else 60
    # What just fits needs no more window, unless a list opens under it.
    fits = shot.viewport.height - (room - 60)
    if not lowest.isdecimal() or int(lowest) <= fits:
        return shot
    height = min(int(lowest) + room, MAX_REACH)
    await tab.set_viewport_size({"width": shot.viewport.width, "height": height})
    await asyncio.sleep(0.3)
    return replace(shot, viewport=Viewport(shot.viewport.width, height))


async def _show_whole_report(tab: Page, shot: Shot) -> Shot:
    """The shot with a window as tall as the printed document; as it was for other pages."""
    if not shot.page.startswith("/report/"):
        return shot
    height = await _eval_string(tab, REPORT_HEIGHT_JS)
    if not height.isdecimal() or int(height) <= shot.viewport.height:
        return shot
    tall = min(int(height), MAX_REACH)
    await _resize(tab, shot.viewport.width, tall)
    return replace(shot, viewport=Viewport(shot.viewport.width, tall))


async def _unfold_status(tab: Page, shot: Shot) -> Shot:
    """The shot with a window wide enough for every step of the form's status bar; as it
    was when no width is enough."""
    for width in range(shot.viewport.width, MAX_FORM_WIDTH + 1, STATUS_ROOM):
        if width != shot.viewport.width:
            await _resize(tab, width, shot.viewport.height)
        if await tab.evaluate(STATUS_FOLDED_JS) is not True:
            return replace(shot, viewport=Viewport(width, shot.viewport.height))
    await _resize(tab, shot.viewport.width, shot.viewport.height)
    return shot


async def _resize(tab: Page, width: int, height: int) -> None:
    await tab.set_viewport_size({"width": width, "height": height})
    await asyncio.sleep(0.3)


async def _show_whole_titles(tab: Page, shot: Shot) -> Shot:
    """No column title cut short in a tab's table or in a new model's list; the shot, with
    the wider window a tab's table may need."""
    if shot.tab is not None:
        return await _widen_table(tab, shot)
    if shot.page.startswith("model:"):
        await _eval_string(tab, WHOLE_TITLES_JS)
    return shot


async def _widen_table(tab: Page, shot: Shot) -> Shot:
    """The shot with a window as wide as the open tab's table needs to show whole titles."""
    wanted = await _eval_string(tab, WIDEN_TABLE_JS)
    if not wanted.isdecimal() or int(wanted) <= shot.viewport.width:
        return shot
    width = min(int(wanted), MAX_TABLE_WIDTH)
    await _resize(tab, width, shot.viewport.height)
    return replace(shot, viewport=Viewport(width, shot.viewport.height))


async def _framing(tab: Page, shot: Shot, found: Sequence[Element]) -> Rect:
    """The part of the page to take: down to the lowest thing on it, so a short list or
    form leaves no big empty area; for one tab, only the tab and what it shows."""
    height = content_height(found, shot.viewport.height)
    if shot.page.startswith("/report/"):
        printed = await _eval_string(tab, PRINTED_BOTTOM_JS)
        height = min(max(height, float(printed) + 40.0), float(shot.viewport.height))
    whole = Rect(0.0, 0.0, float(shot.viewport.width), height)
    if shot.tab is None:
        return whole
    try:
        left, top, width = json.loads(await _eval_string(tab, TABS_BOX_JS))
    except ValueError:
        return whole
    lowest = max((e.y + e.h for e in content(found) if e.y >= top), default=top)
    margin = 12.0
    opened = (e.x + e.w - left for e in found if e.kind is Kind.ITEM)
    width = max(width, *opened, 0.0)
    x, y = max(left - margin, 0.0), max(top - margin, 0.0)
    return Rect(x, y, width + 2.0 * margin, max(lowest - y + 2.0 * margin, 80.0))


async def _take_settled(tab: Page, shot: Shot) -> list[Element]:
    """Save the PNG and map what is on it. Positions are read just before and after the
    screenshot: if the page moved in between (a pop-up still opening, the chatter
    loading), wait and take both again, so outlines land on what the picture shows."""
    found: list[Element] = []
    part = Rect()
    for attempt in range(3):
        before = await _elements(tab)
        part = await _framing(tab, shot, before)
        clip = {"x": part.x, "y": part.y, "width": part.w, "height": part.h}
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
    return seen_in(found, part)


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
