"""Which browser takes the screenshots, with Playwright's launcher faked."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from playwright.async_api import Error as PlaywrightError

from obis.mcp import browser
from obis.mcp.errors import ToolError
from obis.mcp.shots import Shot, Viewport


class StartedError(Exception):
    """A browser started: the test needs no more than that."""


def take_with(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, starts: Callable[[dict[str, Any]], bool]
) -> None:
    async def launch(**options: Any) -> Any:
        if starts(options):
            raise StartedError(options.get("channel") or options.get("executable_path"))
        raise PlaywrightError("Executable doesn't exist at /home/someone/.cache")

    class FakePlaywright:
        async def __aenter__(self) -> Any:
            return SimpleNamespace(chromium=SimpleNamespace(launch=launch))

        async def __aexit__(self, *_: object) -> None: ...

    monkeypatch.setattr(browser, "async_playwright", FakePlaywright)
    shot = Shot(page="/odoo", out=tmp_path / "a.png", viewport=Viewport(1000, 700))
    asyncio.run(browser.screenshots("http://127.0.0.1:1", [shot]))


def test_uses_the_chrome_of_this_computer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(StartedError, match="chrome"):
        take_with(monkeypatch, tmp_path, lambda options: options.get("channel") == "chrome")


def test_uses_a_chromium_of_this_computer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(browser.shutil, "which", lambda name: f"/usr/bin/{name}")
    with pytest.raises(StartedError, match="/usr/bin/chromium"):
        take_with(monkeypatch, tmp_path, lambda options: "executable_path" in options)


def test_says_what_to_install_when_there_is_no_browser(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(ToolError, match="install Google Chrome") as error:
        take_with(monkeypatch, tmp_path, lambda _: False)
    assert "Executable" not in str(error.value)
