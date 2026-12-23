"""Notes around a screenshot: which side each goes, where a crowded one fits, and what
a new field or button note says."""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from odoo_ai.excalidraw import Color, Rect
from odoo_ai.mcp.shots import Element, Kind

from .geometry import CLEARANCE, Point, Segment, any_cross, crosses, lines, text_width
from .schema import NewButton, NewField, NoteSide
from .style import BODY, LINE

MAX_TOP_DRIFT = 400.0
"""How far (canvas units) a note above the screenshot may slide sideways from the
button it points at before its arrow would cut across the screen."""


class Side(Enum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


@dataclass(slots=True)
class NoteRequest:
    """A note to place: what it says, what it points at on the screenshot (in its
    pixels), whether that is outlined, its colour and the side asked for."""

    text: str
    area: Rect | None
    outline: bool
    color: Color
    asked: NoteSide | None


@dataclass(slots=True)
class Placed:
    """A note to place around a screenshot."""

    text: str
    area: Rect | None
    outline: bool
    color: Color
    side: Side
    width: float
    height: float
    spilled: bool = False
    """A header note moved to a side column: its arrow still ends on the top of the
    button, not across the header."""

    @classmethod
    def new(cls, note: NoteRequest, size: tuple[float, float]) -> "Placed":
        """The side is the one nearest to what the note points at (or the one asked
        for): header buttons get their note above, list columns below, fields left or
        right, so arrows stay short and do not cross. `size` is the screenshot's size in
        its pixels."""
        return cls(
            text=note.text,
            area=note.area,
            outline=note.outline,
            color=note.color,
            side=_side_for(note.asked, note.area, size),
            width=text_width(note.text, BODY),
            height=max(len(lines(note.text)), 1) * LINE,
        )

    def center(self) -> tuple[float, float] | None:
        a = self.area
        return None if a is None else (a.x + a.w / 2.0, a.y + a.h / 2.0)

    def order(self) -> float:
        """Rows are read left to right, columns top to bottom; notes about nothing last."""
        c = self.center()
        if c is None:
            return math.inf
        return c[0] if self.side in (Side.TOP, Side.BOTTOM) else c[1]


def _side_for(asked: NoteSide | None, area: Rect | None, size: tuple[float, float]) -> Side:
    if asked == NoteSide.LEFT:
        return Side.LEFT
    if asked == NoteSide.RIGHT:
        return Side.RIGHT
    if area is None:
        return Side.RIGHT
    rx = (area.x + area.w / 2.0) / size[0]
    ry = (area.y + area.h / 2.0) / size[1]
    if ry < 0.2:
        return Side.TOP
    if ry > 0.8:
        return Side.BOTTOM
    return Side.LEFT if rx < 0.4 else Side.RIGHT


def dialog_around(shot_map: Sequence[Element], a: Rect) -> Rect | None:
    """The open pop-up `a` is on, if any."""
    dialog = next((e for e in shot_map if e.kind == Kind.DIALOG and e.name == "dialog"), None)
    if dialog is None:
        return None
    d = dialog.rect()
    return d if d.contains(a, 1.0) else None


def spilled_note_ys(notes: Sequence[Placed], iy: float, scale: float) -> dict[int, float]:
    """Where each header note moved to a side column goes (by index in `notes`): the
    right-most button's note lowest, each one further left above it, so their arrows do
    not cross. `iy` is the screenshot's top on the canvas."""
    spilled = [i for i, n in enumerate(notes) if n.spilled]
    spilled.sort(key=lambda i: _center_x(notes[i]), reverse=True)
    spill_y: dict[int, float] = {}
    above = math.inf
    for i in spilled:
        n = notes[i]
        want = (iy if n.area is None else iy + n.area.y * scale) - n.height - 8.0
        y = min(want, above - n.height - 12.0)
        above = y
        spill_y[i] = y
    return spill_y


def _center_x(n: Placed) -> float:
    c = n.center()
    return 0.0 if c is None else c[0]


def spill_crowded_top_notes(notes: Sequence[Placed], scale: float) -> None:
    """Many header buttons with notes do not fit in one row above the screenshot: the
    later ones would slide far from their button and their arrows cut across the
    screen. Those go to the nearest side column instead, level with the header."""
    top = [n for n in notes if n.side == Side.TOP and n.area is not None]
    top.sort(key=Placed.order)
    after = -math.inf
    for n in top:
        ideal = _center_x(n) * scale - n.width / 2.0
        nx = max(ideal, after)
        if nx - ideal > MAX_TOP_DRIFT:
            n.side = Side.RIGHT
            n.spilled = True
        else:
            after = nx + n.width + 30.0


def free_spot(
    element: Rect,
    size: tuple[float, float],
    image: Rect,
    *,
    obstacles: Sequence[Rect],
    taken: Sequence[Rect],
    arrows: Sequence[Segment],
    corridors: Sequence[Rect],
) -> tuple[Point, Side] | None:
    """An empty spot inside the screenshot next to `element` (right, below, left or
    above it) where a note of `size` covers nothing on the screen nor another note;
    with the side of the element the note is on."""
    w, h = size
    for spot, side in _spots(element, size):
        x, y = spot
        if not (
            x >= image.x + 8.0
            and y >= image.y + 8.0
            and x + w <= image.x + image.w - 8.0
            and y + h <= image.y + image.h - 8.0
        ):
            continue
        box = Rect(x, y, w, h)
        if any(_hits(r, box) for r in obstacles) or any(_hits(r, box) for r in taken):
            continue
        if any(crosses(a, b, box, CLEARANCE) for a, b in arrows):
            continue
        own = ((x + w / 2.0, y + h / 2.0), _tip(element, side))
        if any(crosses(own[0], own[1], r, CLEARANCE) for r in taken):
            continue
        if any(crosses(own[0], own[1], r, 0.0) for r in corridors):
            continue
        if any_cross([own], arrows):
            continue
        return spot, side
    return None


def _spots(e: Rect, size: tuple[float, float]) -> list[tuple[Point, Side]]:
    """Level with the element first, then shifted up or down by a note's height."""
    w, h = size
    gap = 40.0
    spots: list[tuple[Point, Side]] = []
    for shift in (0.0, -1.0, 1.0, -2.0, 2.0):
        y = e.y + e.h / 2.0 - h / 2.0 + shift * (h + 12.0)
        spots.append(((e.x + e.w + gap, y), Side.RIGHT))
        spots.append(((e.x - gap - w, y), Side.LEFT))
    spots.append(((e.x, e.y + e.h + gap), Side.BOTTOM))
    spots.append(((e.x, e.y - gap - h), Side.TOP))
    return spots


def _hits(r: Rect, box: Rect) -> bool:
    m = 6.0
    return (
        box.x < r.x + r.w + m
        and box.x + box.w > r.x - m
        and box.y < r.y + r.h + m
        and box.y + box.h > r.y - m
    )


def _tip(e: Rect, side: Side) -> Point:
    """Where a note's arrow ends: the element's edge on the note's side."""
    match side:
        case Side.RIGHT:
            return (e.x + e.w, e.y + e.h / 2.0)
        case Side.LEFT:
            return (e.x, e.y + e.h / 2.0)
        case Side.BOTTOM:
            return (e.x + e.w / 2.0, e.y + e.h)
        case Side.TOP:
            return (e.x + e.w / 2.0, e.y)


def field_note(f: NewField) -> str:
    """A new field's note, the team's short format: "[NEW] Approver (x_approver),
    many2one to res.users", then one short line per rule in plain words ("invisible
    when in Draft", "readonly once Approved")."""
    out = [f"[NEW] {f.label} ({f.technical}), {short_type(f.field_type)}"]
    for key, value in (
        ("required", f.required),
        ("default", f.default),
        ("invisible", f.invisible),
        ("readonly", f.readonly),
        ("limited to", f.domain),
        ("computed as", f.compute),
        ("", f.extra),
    ):
        if value is not None and value.strip():
            out.append(f"{key} {value.strip()}".strip())
    return "\n".join(out)


def short_type(field_type: str) -> str:
    """ "many2one (res.users)" -> "many2one to res.users", "Date" -> "date"."""
    words = [w for w in re.split(r"[ ()]", field_type) if w]
    kind = (words[0] if words else "field").lower()
    if len(words) > 1 and (kind.endswith("2one") or kind.endswith("2many")):
        return f"{kind} to {words[1]}"
    return kind


def button_note(b: NewButton) -> str:
    """The same for a new button: no method names, they are for the developer's code."""
    kind = "Smart button" if b.smart else "Button"
    out = [f'[NEW] {kind} "{b.label}"']
    for key, value in (("invisible", b.invisible), ("on click:", b.action)):
        if value is not None and value.strip():
            out.append(f"{key} {value.strip()}")
    out.extend(b.lines)
    return "\n".join(out)
