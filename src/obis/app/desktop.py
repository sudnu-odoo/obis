"""The desktop windows (pywebview) and the native dialogs the UI asks for."""

from __future__ import annotations

import json
import os
import threading
import webbrowser
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

import webview
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWidgets import QApplication
from webview.platforms import qt as webview_qt

APP_NAME = "Obis"
DESKTOP_ENTRY = "obis"
"""The name of the installed menu entry (packaging/deb/obis.desktop)."""
ICON = Path(__file__).parent / "assets" / "icon.png"
DIAGRAM_SESSION_EVENT = "diagram-session"
DIAGRAM_DOCKED_EVENT = "diagram-docked"


class Desktop:
    def __init__(self, url: str, emit: Callable[[str, Any], None]) -> None:
        self._url = url
        self._emit = emit
        self._main: webview.Window | None = None
        self._diagram: webview.Window | None = None
        self._lock = threading.Lock()

    def run(self, on_closed: Callable[[], None]) -> None:
        self._main = webview.create_window(
            APP_NAME,
            self._url,
            width=1400,
            height=900,
            min_size=(900, 600),
            # pywebview blocks selecting text unless asked: answers must be copyable.
            text_select=True,
        )
        self._main.events.closed += self.dock_diagram
        self._main.events.closed += on_closed
        if os.environ.get("WAYLAND_DISPLAY"):
            # Native Wayland first; X11 (which needs libxcb-cursor0) only as a fallback.
            os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
        _belong_to_the_menu_entry()
        _answer_permissions_with_qt6_enums()
        _share_one_profile()
        webview.start(gui="qt", private_mode=False, icon=str(ICON))

    def pick_folder(self, title: str) -> str | None:
        return _first(self._window().create_file_dialog(webview.FOLDER_DIALOG))

    def pick_file(self, title: str, extensions: list[str]) -> str | None:
        dialog = self._window().create_file_dialog
        return _first(dialog(webview.OPEN_DIALOG, file_types=_file_types(title, extensions)))

    def pick_save_path(self, title: str, suggested_name: str, extensions: list[str]) -> str | None:
        dialog = self._window().create_file_dialog
        return _first(
            dialog(
                webview.SAVE_DIALOG,
                save_filename=suggested_name,
                file_types=_file_types(title, extensions),
            )
        )

    def confirm(self, message: str, title: str) -> bool:
        return bool(self._window().create_confirmation_dialog(title, message))

    def set_zoom(self, size: float) -> None:
        for window in (self._main, self._diagram):
            if window is not None:
                _zoom(window, size)

    @staticmethod
    def open_url(url: str) -> None:
        webbrowser.open(url)

    def open_diagram(self, target: dict[str, str]) -> None:
        title = f"{target['title']} — Diagram"
        with self._lock:
            if self._diagram is not None:
                self._diagram.set_title(title)
                self._diagram.restore()
                self._emit(DIAGRAM_SESSION_EVENT, target)
                return
            url = f"{self._url}&diagram={quote(json.dumps(target))}"
            self._diagram = webview.create_window(
                title, url, width=1100, height=800, text_select=True
            )
            self._diagram.events.closed += self._diagram_closed

    def dock_diagram(self) -> None:
        with self._lock:
            window, self._diagram = self._diagram, None
        if window is not None:
            window.destroy()

    def _diagram_closed(self) -> None:
        with self._lock:
            self._diagram = None
        self._emit(DIAGRAM_DOCKED_EVENT, None)

    def _window(self) -> webview.Window:
        if self._main is None:
            raise RuntimeError("The window is not open yet")
        return self._main


def _first(chosen: Any) -> str | None:
    if not chosen:
        return None
    return chosen if isinstance(chosen, str) else chosen[0]


def _file_types(title: str, extensions: list[str]) -> tuple[str, ...]:
    if not extensions:
        return ()
    return (f"{title} ({';'.join('*.' + e for e in extensions)})",)


class _Zoomer(QObject):
    """Carries zoom requests from worker threads to the Qt thread that owns the views."""

    requested = pyqtSignal(object, float)

    def __init__(self) -> None:
        super().__init__()
        self.moveToThread(QApplication.instance().thread())
        self.requested.connect(lambda view, size: view.setZoomFactor(size))


_zoomer: _Zoomer | None = None


def _zoom(window: webview.Window, size: float) -> None:
    global _zoomer  # noqa: PLW0603 - one per process, created once Qt runs
    _zoomer = _zoomer or _Zoomer()
    _zoomer.requested.emit(window.native.webview, size)


_GRANTED_FEATURES = {
    QWebEnginePage.Feature.ClipboardReadWrite,
    QWebEnginePage.Feature.MediaAudioCapture,
    QWebEnginePage.Feature.MediaVideoCapture,
    QWebEnginePage.Feature.MediaAudioVideoCapture,
}


def _answer_permission(page: QWebEnginePage, url: Any, feature: QWebEnginePage.Feature) -> None:
    policy = QWebEnginePage.PermissionPolicy
    granted = feature in _GRANTED_FEATURES
    page.setFeaturePermission(
        url, feature, policy.PermissionGrantedByUser if granted else policy.PermissionDeniedByUser
    )


def _belong_to_the_menu_entry() -> None:
    """The dock finds the app's name and icon by the window's class: started as
    `python -m obis.app.main`, the window would be "main.py" and get a blank icon."""
    os.environ["RESOURCE_NAME"] = DESKTOP_ENTRY
    QGuiApplication.setDesktopFileName(DESKTOP_ENTRY)
    QGuiApplication.setApplicationName(APP_NAME)


def _answer_permissions_with_qt6_enums() -> None:
    """pywebview answers permission requests with plain ints, which PyQt6 rejects by aborting
    the whole app (first seen when the UI copies to the clipboard)."""
    webview_qt.BrowserView.WebPage.onFeaturePermissionRequested = _answer_permission


def _share_one_profile() -> None:
    """pywebview gives every window its own profile on the same storage folder. Two
    profiles on one folder block each other: opening a second window froze the first."""
    webview_qt.QWebEngineProfile = cache(webview_qt.QWebEngineProfile)
