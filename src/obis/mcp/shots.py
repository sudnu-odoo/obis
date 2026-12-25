"""What a screenshot is asked for and what it shows: the types shared by the browser,
the anchors and the spec layout."""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from obis.excalidraw import Rect


class Kind(StrEnum):
    """What an `Element` is. The page script names kinds from `KINDS`, so Python and
    JavaScript spell them the same."""

    # An open pop-up (named "dialog") or one of its buttons.
    DIALOG = "dialog"
    STATUSBAR = "statusbar"
    # One step of the status bar.
    STATUS = "status"
    # A choice of an opened list, or something crossed out (see `dress`).
    ITEM = "item"
    ACTIVITY = "activity"
    MESSAGE = "message"
    # A list cell of one of the first rows.
    CELL = "cell"
    FIELD = "field"
    LABEL = "label"
    COLUMN = "column"
    BUTTON = "button"
    TAB = "tab"
    # Any other short visible text.
    TEXT = "text"
    # A kind this version does not know (e.g. from an older saved map).
    UNKNOWN = "unknown"

    @classmethod
    def named(cls, name: str) -> "Kind | None":
        """The known kind called `name`."""
        return _KNOWN.get(name)


KINDS: tuple[Kind, ...] = tuple(k for k in Kind if k is not Kind.UNKNOWN)
_KNOWN = {k.value: k for k in KINDS}


@dataclass(frozen=True, slots=True)
class Element:
    """Something visible on a screenshot, in the screenshot's own pixels: a field, its
    label, a button, a list column, a tab, or another short visible text."""

    kind: Kind
    # Technical name when Odoo gives one (field, column, button), else empty.
    name: str
    text: str
    x: float
    y: float
    w: float
    h: float

    def rect(self) -> Rect:
        return Rect(self.x, self.y, self.w, self.h)

    def anchor_text(self) -> str:
        """How an anchor names it: `kind:name`, or `kind:"text"` when it has no name."""
        name = self.name or f'"{self.text}"'
        return f"{self.kind.value}:{name}"

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "name": self.name,
            "text": self.text,
            "x": self.x,
            "y": self.y,
            "w": self.w,
            "h": self.h,
        }

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "Element":
        kind = _KNOWN.get(raw["kind"], Kind.UNKNOWN)
        return cls(
            kind,
            str(raw["name"]),
            str(raw["text"]),
            *(float(raw[k]) for k in ("x", "y", "w", "h")),
        )


def elements_from_json(raw: str) -> list[Element]:
    return [Element.from_json(e) for e in json.loads(raw)]


def elements_to_json(elements: Sequence[Element]) -> str:
    return json.dumps([e.to_json() for e in elements], separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True, slots=True)
class PopupFailed:
    """Odoo could not open the scenario's pop-up (`why`): the spec draws it instead."""

    page: str
    why: str

    def __str__(self) -> str:
        return (
            f"{self.page}: Odoo could not open the pop-up ({self.why}), "
            "so it is drawn beside the screen."
        )


@dataclass(frozen=True, slots=True)
class OtherProblem:
    """Anything else a scenario could not show, worded for the assistant."""

    text: str

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True)
class ClickFailed(OtherProblem):
    """A step of the scenario had nothing to click: the picture shows the page before it."""


ShotProblem = PopupFailed | OtherProblem


@dataclass(slots=True)
class Capture:
    """What a screenshot shows, and what could not be done for it."""

    map: list[Element] = field(default_factory=list)
    problems: list[ShotProblem] = field(default_factory=list)
    # Why there is no picture; the others of the batch are good all the same.
    failed: str | None = None


@dataclass(frozen=True, slots=True)
class Viewport:
    """Size of the browser window, in pixels."""

    width: int = 1440
    height: int = 900


@dataclass(frozen=True, slots=True)
class ShotScenario:
    """What to do around one screenshot (see `scenario`)."""

    # The record's model, for removing the copy afterwards.
    model: str = ""
    # Script making the copy; answers {"page", "copy"} or {"error"}. `scenario.on_page`
    # tells it the record's page, known once a prototype's records exist.
    setup: str | None = None
    # Script choosing the view and ticking rows, before the click.
    arrange: str | None = None
    # What to click once the page is open, in order, by the text on it.
    clicks: tuple[str, ...] = ()
    # Script opening a pop-up over the page.
    popup: str | None = None
    # Script showing example values, crossed out things and so on, last.
    dress: str | None = None
    # Room it needs under what the notes are about, for the opened list of a field.
    room: int = 60


@dataclass(frozen=True, slots=True)
class Shot:
    """One page to capture: where to go, how large, and where to save the PNG."""

    # A path on the local Odoo, like `/odoo/sales`.
    page: str
    out: Path
    viewport: Viewport = Viewport()
    scenario: ShotScenario | None = None
    # Hide the chatter, so the form takes the whole width.
    hide_chatter: bool = False
    # Fields the spec points at: when one is in a closed tab, that tab is opened.
    want: tuple[str, ...] = ()
    # What the notes are about, by name or text: the picture reaches down to it.
    look_at: tuple[str, ...] = ()
    # Only this tab of the form, by its label, with its table as wide as it needs.
    tab: str | None = None
    # The model shown: opens a record whose own page turns out to be a list.
    model: str | None = None


@dataclass(frozen=True, slots=True)
class Prepare:
    """Scripts run in the logged-in page around the screenshots: `setup` prepares the
    database and answers a JSON string, whose `pages` map placeholder pages (like
    `model:x_matrix`) to real ones and whose `error` stops the shots; `undo` turns that
    answer into a script that removes what was prepared. It always runs."""

    setup: str
    undo: Callable[[str], str]


def content(elements: Sequence[Element]) -> list[Element]:
    """What a page is about: its fields, columns and buttons; its loose texts only when
    there is nothing else (a report)."""
    return [e for e in elements if e.kind is not Kind.TEXT] or list(elements)


def content_height(elements: Sequence[Element], window: int) -> float:
    """How tall the screenshot needs to be: the lowest element plus a margin, at least a
    third of the window, at most all of it."""
    height = float(window)
    lowest = max((e.y + e.h for e in content(elements)), default=0.0)
    if lowest <= 0.0:
        return height
    return min(max(lowest + 60.0, height / 3.0), height)


def seen_in(elements: Sequence[Element], part: Rect) -> list[Element]:
    """What is inside a part of the page, placed from that part's corner."""
    return [
        replace(e, x=e.x - part.x, y=e.y - part.y)
        for e in elements
        if part.contains(e.rect(), 2.0) or (part.x, part.y) == (0.0, 0.0)
    ]


def same_places(a: Sequence[Element], b: Sequence[Element]) -> bool:
    """The same things at the same places (within 2 pixels)."""
    return len(a) == len(b) and all(
        p.kind == q.kind
        and p.name == q.name
        and abs(p.x - q.x) <= 2.0
        and abs(p.y - q.y) <= 2.0
        and abs(p.w - q.w) <= 2.0
        and abs(p.h - q.h) <= 2.0
        for p, q in zip(a, b, strict=True)
    )
