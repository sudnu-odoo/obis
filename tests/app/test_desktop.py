from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
import webview
from PyQt6.QtGui import QGuiApplication
from webview.event import Event
from webview.platforms import qt as webview_qt

from obis.app.desktop import DESKTOP_ENTRY, DIAGRAM_DOCKED_EVENT, Desktop
from obis.app.events import EventBus

TARGET = {"project": "Acme", "sessionId": "s1", "title": "Returns"}


class FakeWindow:
    def __init__(self, title: str) -> None:
        self.title = title
        self.is_open = True
        self.events = type("Events", (), {"closed": Event(self, should_lock=True)})()

    def destroy(self) -> None:
        self.is_open = False
        self.events.closed.set()


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> list[FakeWindow]:
    opened: list[FakeWindow] = []

    def create_window(title: str, *_: object, **__: object) -> FakeWindow:
        opened.append(FakeWindow(title))
        return opened[-1]

    monkeypatch.setattr(webview, "create_window", create_window)
    monkeypatch.setattr(webview, "start", lambda **_: None)
    monkeypatch.setattr(webview_qt, "QWebEngineProfile", lambda name: object())
    monkeypatch.setattr(
        webview_qt.BrowserView.WebPage,
        "onFeaturePermissionRequested",
        webview_qt.BrowserView.WebPage.onFeaturePermissionRequested,
    )
    return opened


def test_closing_the_main_window_closes_the_drawing_too(windows: list[FakeWindow]) -> None:
    emitted: list[str] = []
    ended: list[bool] = []
    desktop = Desktop("http://app", lambda event, _: emitted.append(event))
    desktop.run(on_closed=lambda: ended.append(True))
    desktop.open_diagram(TARGET)
    main, drawing = windows

    main.destroy()

    assert not drawing.is_open
    assert emitted == [DIAGRAM_DOCKED_EVENT]
    assert ended == [True]


def test_every_window_uses_the_same_browser_profile(windows: list[FakeWindow]) -> None:
    Desktop("http://app", lambda *_: None).run(on_closed=lambda: None)

    first = webview_qt.QWebEngineProfile("pywebview")

    assert webview_qt.QWebEngineProfile("pywebview") is first


def test_events_after_the_server_stopped_are_dropped() -> None:
    bus = EventBus()
    loop = asyncio.new_event_loop()
    bus.bind(loop)
    loop.close()

    bus.emit(DIAGRAM_DOCKED_EVENT)


def test_the_window_belongs_to_the_installed_menu_entry(windows: list[FakeWindow]) -> None:
    Desktop("http://app", lambda *_: None).run(on_closed=lambda: None)
    entry = Path(__file__).parents[2] / "packaging" / "deb" / f"{DESKTOP_ENTRY}.desktop"
    assert f"StartupWMClass={DESKTOP_ENTRY}" in entry.read_text()
    assert QGuiApplication.desktopFileName() == DESKTOP_ENTRY
    assert os.environ["RESOURCE_NAME"] == DESKTOP_ENTRY
