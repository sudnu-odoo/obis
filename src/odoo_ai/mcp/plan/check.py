"""What a reader would trip over in the finished layout, as warnings."""

import itertools
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from odoo_ai.excalidraw import Rect

from .geometry import Point, crosses, crossing_arrows, overlapping_arrows

if TYPE_CHECKING:
    from .layout import Builder

_STEPS = tuple(i / 20.0 for i in range(1, 20))


class LayoutCheck:
    """The check part of the layout `Builder`."""

    def check_layout(self: "Builder") -> None:
        """What a reader would trip over, as warnings to fix: a note covering a
        screenshot, an arrow crossing a screenshot it does not point into."""
        els = self.made_elements()
        screens = [
            (name, r)
            for name, image in self.images.items()
            if (r := self.scene.bounds([image])) is not None
        ]
        inside_on_purpose = set(self.placed_inside)
        found: list[str] = []
        arrows: list[list[Point]] = []
        starts: list[str] = []
        texts: list[tuple[str, str, Rect]] = []
        for e in els:
            kind = e.get("type")
            if kind == "text":
                text = _str(e.get("text"))
                r = Rect(_num(e, "x"), _num(e, "y"), _num(e, "width"), _num(e, "height"))
                texts.append((_str(e.get("id")), text[:30], r))
                if _str(e.get("id")) not in inside_on_purpose:
                    found.extend(_covered(text, r, screens))
            elif kind == "arrow":
                points = arrow_points(e)
                arrows.append(points)
                starts.append(_start_id(e))
                found.extend(_crossed_screens(points, screens))
        for points, own in zip(arrows, starts, strict=True):
            legs = list(itertools.pairwise(points))
            for element_id, text, r in texts:
                inner = Rect(r.x + 3.0, r.y + 3.0, r.w - 6.0, r.h - 6.0)
                if element_id != own and any(crosses(a, b, inner, 0.0) for a, b in legs):
                    found.append(
                        f'An arrow runs through the text "{text}": move that note (`side`) or '
                        "point at another element."
                    )
        if crossing_arrows(arrows):
            found.append(
                "Two arrows cross: order the notes like what they point at, or set a note's `side`."
            )
        found.extend(_overlapping_texts(texts))
        if overlapping_arrows(arrows):
            found.append(
                "Two arrows run on the same line: point the notes or links at different "
                "elements, or set a note's `side`."
            )
        self.warnings.extend(sorted(set(found)))


def _covered(text: str, r: Rect, screens: Sequence[tuple[str, Rect]]) -> list[str]:
    return [
        f'The text "{text[:30]}" covers screenshot {name}: shorten it, or put the note on the '
        "other `side`."
        for name, s in screens
        if r.x < s.x + s.w and r.x + r.w > s.x and r.y < s.y + s.h and r.y + r.h > s.y
    ]


def _inside(p: Point, r: Rect) -> bool:
    return r.x + 2.0 < p[0] < r.x + r.w - 2.0 and r.y + 2.0 < p[1] < r.y + r.h - 2.0


def _crossed_screens(points: Sequence[Point], screens: Sequence[tuple[str, Rect]]) -> list[str]:
    if not points:
        return []
    first, last = points[0], points[-1]
    found = []
    for name, r in screens:
        if _inside(first, r) or _inside(last, r):
            continue
        if any(_leg_inside(a, b, r) for a, b in itertools.pairwise(points)):
            found.append(
                f"An arrow crosses screenshot {name}: link from a button with `from_anchor`, or "
                "put the screens in another order."
            )
    return found


def _leg_inside(a: Point, b: Point, r: Rect) -> bool:
    if max(a[0], b[0]) <= r.x + 2.0 or min(a[0], b[0]) >= r.x + r.w - 2.0:
        return False
    if max(a[1], b[1]) <= r.y + 2.0 or min(a[1], b[1]) >= r.y + r.h - 2.0:
        return False
    return any(_inside((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), r) for t in _STEPS)


def _overlapping_texts(texts: Sequence[tuple[str, str, Rect]]) -> list[str]:
    found = []
    for i, (_, a_text, p) in enumerate(texts):
        for _, b_text, q in texts[i + 1 :]:
            if p.x < q.x + q.w and q.x < p.x + p.w and p.y < q.y + q.h and q.y < p.y + p.h:
                found.append(
                    f'The texts "{a_text}" and "{b_text}" overlap: shorten one or move it (`side`).'
                )
    return found


def arrow_points(e: dict[str, Any]) -> list[Point]:
    """An arrow's points on the canvas."""
    x0, y0 = _num(e, "x"), _num(e, "y")
    raw = e.get("points")
    if not isinstance(raw, list):
        return []
    return [(x0 + _coord(q, 0), y0 + _coord(q, 1)) for q in raw]


def _coord(q: Any, i: int) -> float:
    if isinstance(q, list) and len(q) > i:
        return _as_f64(q[i])
    return 0.0


def _start_id(e: dict[str, Any]) -> str:
    binding = e.get("startBinding")
    return _str(binding.get("elementId")) if isinstance(binding, dict) else ""


def _num(e: dict[str, Any], key: str) -> float:
    return _as_f64(e.get(key))


def _as_f64(v: Any) -> float:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else 0.0


def _str(v: Any) -> str:
    return v if isinstance(v, str) else ""
