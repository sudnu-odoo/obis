"""Links between screens, routed in lanes so they cross no note and no other link."""

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from odoo_ai.excalidraw import Color, OnImage, Point, Rect
from odoo_ai.mcp import anchors
from odoo_ai.mcp.errors import ToolError

from .geometry import CLEARANCE, any_cross, crosses, text_width
from .geometry import Point as Spot
from .notes import Side
from .schema import Link, ShotData
from .style import SMALL, at

if TYPE_CHECKING:
    from .layout import Builder

MAX_LINK_INSIDE = 150.0
"""How far a link may run inside a screen to reach its element; farther, it stops at
the screen's border, level with the outlined element."""

LANE_GAP = 22.0
"""How far apart two arrows running side by side are."""


class Margin(Enum):
    """The side of the screens a link between stacked screens runs down."""

    LEFT = "left"
    RIGHT = "right"

    def other(self) -> "Margin":
        return Margin.RIGHT if self is Margin.LEFT else Margin.LEFT

    def step(self) -> float:
        """From one lane to the next, outward from the screens."""
        return -LANE_GAP if self is Margin.LEFT else LANE_GAP


class Lane(Enum):
    """Where in its margin a link runs: next to the screens, or beyond the notes beside
    them, so it crosses none of their arrows."""

    INNER = "inner"
    OUTER = "outer"


class Toward(Enum):
    """Where the other end of a link is, seen from one end."""

    ABOVE = "above"
    BELOW = "below"

    @staticmethod
    def of(y: float, other_y: float) -> "Toward":
        """From an end at `y`, the other end at `other_y`."""
        return Toward.ABOVE if other_y < y else Toward.BELOW


@dataclass(frozen=True, slots=True)
class Ends:
    """The two screens of a link (canvas units) and the elements it joins on them."""

    from_: Rect
    to: Rect
    start: Rect | None
    end: Rect | None

    def stacked(self) -> tuple[Spot, Spot]:
        """One below the other: from the element's bottom to the target's top."""
        f, t = self.from_, self.to
        if self.start is None:
            sx, sy = f.x + f.w / 2.0, f.y + f.h + 6.0
        else:
            sx, sy = mid(self.start)[0], self.start.y + self.start.h + 4.0
        if self.end is None:
            ex, ey = _clamp(sx, t.x, t.x + t.w), t.y - 6.0
        else:
            ex, ey = mid(self.end)[0], self.end.y - 4.0
        return (sx, sy), (ex, ey)


@dataclass(frozen=True, slots=True)
class Route:
    """A link's path: its ends, the corners between and where its label goes."""

    start: Spot
    end: Spot
    via: list[Spot]
    label: Spot


def mid(r: Rect) -> Spot:
    return (r.x + r.w / 2.0, r.y + r.h / 2.0)


def _clamp(v: float, low: float, high: float) -> float:
    return low if v < low else high if v > high else v


def _signum(v: float) -> float:
    return math.copysign(1.0, v)


class LinkRouting:
    """The link part of the layout `Builder`."""

    def free_lane(
        self: "Builder", x: float, step: float, y0: float, y1: float, limit: float | None
    ) -> float:
        """A free x for a vertical run from y0 to y1: from `x`, stepping by `step`
        (outward from the screens), until no other link runs there and no text is
        crossed. `limit` keeps a run between two screens inside their gap."""
        y0, y1 = min(y0, y1), max(y0, y1)
        lanes = [lx for lx, top, bottom in self.lanes if top < y1 and y0 < bottom]
        texts = [
            (t.x - 6.0, t.x + t.w + 6.0) for t in self.text_rects() if t.y < y1 and y0 < t.y + t.h
        ]
        near = LANE_GAP - 2.0
        lane = x
        for _ in range(40):
            if limit is not None and (lane - limit) * _signum(step) > 0.0:
                break
            if not any(abs(lx - lane) < near for lx in lanes) and not any(
                a < lane < b for a, b in texts
            ):
                return lane
            lane += step
        lane = x
        while any(abs(lx - lane) < near for lx in lanes):
            lane += step
        return lane

    def free_port(self: "Builder", p: Spot, other: Toward) -> Spot:
        """`p`, moved away from `other` (then towards it) until no other link starts or
        ends there. Moving away from the other end keeps its lane off a note's arrow
        ending at the same height."""
        sign = -1.0 if other is Toward.ABOVE else 1.0
        port = p
        for i in [*range(9), *range(-1, -9, -1)]:
            q = (p[0], p[1] + sign * 10.0 * i)
            if not self._port_used(q):
                port = q
                break
        self.ports.append(port)
        return port

    def _port_used(self: "Builder", q: Spot) -> bool:
        return any(abs(u[0] - q[0]) < 12.0 and abs(u[1] - q[1]) < 8.0 for u in self.ports) or any(
            abs(u[0] - q[0]) < 700.0 and u[1] - 8.0 < q[1] < u[2] + 8.0 for u in self.rows
        )

    def arrow_paths(self: "Builder") -> list[list[Spot]]:
        """The points of every arrow made so far, on the canvas."""
        return [path for _, path in self.made_arrows()]

    def link(self: "Builder", index: int, link: Link, shots: Mapping[str, ShotData]) -> None:
        source = self.images.get(link.from_)
        target = self.images.get(link.to)
        if source is None or target is None:
            raise ToolError(f'The link from "{link.from_}" to "{link.to}" names an unknown screen.')
        color = self.next_color()
        whole = link.from_anchor is None and link.to_anchor is None
        ends = Ends(
            from_=self.scene.bounds([source]) or Rect(),
            to=self.scene.bounds([target]) or Rect(),
            start=self._link_end(
                link,
                image=source,
                screen=link.from_,
                anchor=link.from_anchor,
                color=color,
                shots=shots,
            ),
            end=self._link_end(
                link, image=target, screen=link.to, anchor=link.to_anchor, color=color, shots=shots
            ),
        )
        beside = ends.to.x >= ends.from_.x + ends.from_.w
        p, q = self._gap_ends(link, ends) if beside else ends.stacked()
        if self._screen_between(source, target, p, q):
            self.warnings.append(
                f"The link {link.from_} -> {link.to} is not drawn: other screens are between "
                "them. Put the two screens one after the other (or side by side with "
                "`horizontal`)."
            )
            return
        route = self._gap_route(ends, p, q) if beside else self._margin_route(index, link, ends)
        arrow, _ = self.scene.add_flow_via(
            Point(*route.start), route.via, Point(*route.end), color, None
        )
        label = None
        if link.label is not None:
            label = self.scene.add_text(link.label, at(*route.label), SMALL, color)
        if whole:
            self.scene.style_line(arrow, color, True)
        self.made.append(arrow)
        if label is not None:
            self.made.append(label)

    def _screen_between(self: "Builder", source: str, target: str, p: Spot, q: Spot) -> bool:
        """A screenshot between the two would be crossed: the link is not drawn."""
        x0, x1 = min(p[0], q[0]), max(p[0], q[0])
        y0, y1 = min(p[1], q[1]), max(p[1], q[1])
        for image in self.images.values():
            if image in (source, target):
                continue
            r = self.scene.bounds([image])
            if (
                r is not None
                and r.x < x1
                and r.x + r.w > x0
                and r.y < max(y1, y0 + 1.0)
                and r.y + r.h > y0
            ):
                return True
        return False

    def _link_end(
        self: "Builder",
        link: Link,
        *,
        image: str,
        screen: str,
        anchor: str | None,
        color: Color,
        shots: Mapping[str, ShotData],
    ) -> Rect | None:
        """The element `anchor` names on a link's screen, outlined, in canvas units;
        `None` (the screen itself) without an anchor or when it is not there (a
        warning)."""
        if anchor is None:
            return None
        shot = shots.get(screen)
        a = None
        if shot is not None:
            try:
                a = anchors.locate(shot.map, anchors.parse_anchor(anchor))
            except ToolError:
                a = None
        if a is None:
            self.warnings.append(
                f'The link {link.from_} -> {link.to}: "{anchor}" is not on screen {screen}, so it '
                "goes to the screen itself: point it at something listed there."
            )
            return None
        corner = OnImage(image, a.x - 4.0, a.y - 4.0)
        self.made.append(self.scene.add_highlight(corner, (a.w + 8.0, a.h + 8.0), color))
        x0, y0 = self.on_image(image, a.x, a.y)
        x1, y1 = self.on_image(image, a.x + a.w, a.y + a.h)
        return Rect(x0, y0, x1 - x0, y1 - y0)

    def _gap_ends(self: "Builder", link: Link, ends: Ends) -> tuple[Spot, Spot]:
        """Side by side: from the element's right side (or the screen's right edge) to
        the target's left side (or the next screen's left edge), on free ports."""
        f, t = ends.from_, ends.to
        r = ends.start
        if r is None:
            sx, sy = f.x + f.w + 6.0, f.y + f.h / 2.0
        elif f.x + f.w - (r.x + r.w) > MAX_LINK_INSIDE:
            sx, sy = f.x + f.w + 6.0, mid(r)[1]
        else:
            sx, sy = r.x + r.w + 4.0, mid(r)[1]
        r = ends.end
        if r is None:
            ex, ey = t.x - 6.0, _clamp(sy, t.y, t.y + t.h)
        elif r.x - t.x > MAX_LINK_INSIDE:
            ex, ey = t.x - 6.0, mid(r)[1]
        else:
            ex, ey = r.x - 4.0, mid(r)[1]
        sx, sy = self.free_port((sx, sy), Toward.of(sy, ey))
        ex, ey = self.free_port((ex, ey), Toward.of(ey, sy))
        self._learn_leg(link.from_, Side.RIGHT, sy - f.y)
        self._learn_leg(link.to, Side.LEFT, ey - t.y)
        return (sx, sy), (ex, ey)

    def _learn_leg(self: "Builder", screen: str, side: Side, y: float) -> None:
        self.learnt.legs.setdefault(screen, []).append((side, y))

    def _gap_route(self: "Builder", ends: Ends, p: Spot, q: Spot) -> Route:
        """Out of the first screen into the gap between the two, along it, then into the
        next: the label sits in the gap, never on a screenshot."""
        centre = (ends.from_.x + ends.from_.w + ends.to.x) / 2.0
        gx = self.free_lane(centre, LANE_GAP, p[1], q[1], ends.to.x - 8.0)
        self.lanes.append((gx, min(p[1], q[1]), max(p[1], q[1])))
        return Route(
            start=p, end=q, via=[(gx, p[1]), (gx, q[1])], label=(gx + 8.0, (p[1] + q[1]) / 2.0)
        )

    def _margin_route(self: "Builder", index: int, link: Link, ends: Ends) -> Route:
        """One below the other: out sideways to a margin, down it, and in sideways to
        the target, as in the team's specs; it never runs through the middle of a
        screenshot. The margin and lane are the ones crossing the fewest notes and
        arrows, decided in the first pass and kept in the next."""
        texts = self.text_rects()
        way = self.hints.sides.get(index)
        if way is None:
            way = self._best_way(ends, texts)
        margin, lane = way
        self.learnt.sides[index] = way
        sp, ep, _ = self._margin_path(ends, texts, margin, lane)
        sp = self.free_port(sp, Toward.of(sp[1], ep[1]))
        ep = self.free_port(ep, Toward.of(ep[1], sp[1]))
        side = Side.LEFT if margin is Margin.LEFT else Side.RIGHT
        self._learn_leg(link.from_, side, sp[1] - ends.from_.y)
        self._learn_leg(link.to, side, ep[1] - ends.to.y)
        mx = self.free_lane(
            lane_start(ends, texts, margin, lane, (sp[1], ep[1])), margin.step(), sp[1], ep[1], None
        )
        self.lanes.append((mx, min(sp[1], ep[1]), max(sp[1], ep[1])))
        text_w = 0.0 if link.label is None else text_width(link.label, SMALL)
        lx = mx - 10.0 - text_w if margin is Margin.LEFT else mx + 10.0
        return Route(
            start=sp, end=ep, via=[(mx, sp[1]), (mx, ep[1])], label=(lx, (sp[1] + ep[1]) / 2.0)
        )

    def _best_way(self: "Builder", ends: Ends, texts: Sequence[Rect]) -> tuple[Margin, Lane]:
        start = ends.start
        near = (
            Margin.LEFT
            if start is None or mid(start)[0] < ends.from_.x + ends.from_.w / 2.0
            else Margin.RIGHT
        )
        drawn = [list(itertools.pairwise(path)) for path in self.arrow_paths()]
        ways = [
            (near, Lane.INNER),
            (near.other(), Lane.INNER),
            (near, Lane.OUTER),
            (near.other(), Lane.OUTER),
        ]
        scores = [_hits(self._margin_path(ends, texts, m, ln), texts, drawn) for m, ln in ways]
        return ways[scores.index(min(scores))]

    def _margin_path(
        self: "Builder", ends: Ends, texts: Sequence[Rect], margin: Margin, lane: Lane
    ) -> tuple[Spot, Spot, float]:
        """Where a link down `margin` leaves and enters its screens, and the x of its
        lane. Out of an element to the screen's edge; from deep inside the screen, from
        the edge itself (the element is outlined), so the arrow does not run across the
        screen."""
        left = margin is Margin.LEFT
        f, t = ends.from_, ends.to
        if ends.start is None:
            sp = (f.x if left else f.x + f.w, f.y + f.h * 0.9)
        else:
            sp = _out(ends.start, f, left)
        if ends.end is None:
            ep = (t.x if left else t.x + t.w, t.y + 20.0)
        else:
            ep = _out(ends.end, t, left)
        mx = self.free_lane(
            lane_start(ends, texts, margin, lane, (sp[1], ep[1])), margin.step(), sp[1], ep[1], None
        )
        return sp, ep, mx


def _out(r: Rect, img: Rect, left: bool) -> Spot:
    edge, inner = (img.x, r.x) if left else (img.x + img.w, r.x + r.w)
    x = edge if abs(inner - edge) > MAX_LINK_INSIDE else inner
    return (x - 4.0 if left else x + 4.0, mid(r)[1])


def _hits(
    way: tuple[Spot, Spot, float],
    texts: Sequence[Rect],
    drawn: Sequence[Sequence[tuple[Spot, Spot]]],
) -> int:
    sp, ep, mx = way
    path = [sp, (mx, sp[1]), (mx, ep[1]), ep]
    legs = list(itertools.pairwise(path))
    through_texts = sum(1 for r in texts if any(crosses(a, b, r, CLEARANCE) for a, b in legs))
    crossed = sum(1 for other in drawn if any_cross(legs, other))
    return through_texts * 2 + crossed


def lane_start(
    ends: Ends, texts: Sequence[Rect], margin: Margin, lane: Lane, span: tuple[float, float]
) -> float:
    """The x where a lane down `margin` over the heights `span` starts looking for room."""
    f, t = ends.from_, ends.to
    y0, y1 = min(span), max(span)
    beside = [r for r in texts if r.y < y1 and r.y + r.h > y0]
    if margin is Margin.LEFT:
        edge = min(f.x, t.x)
        notes = min([edge, *(r.x for r in beside if r.x + r.w <= edge)])
        return notes - 25.0 if lane is Lane.OUTER else edge - 25.0
    edge = max(f.x + f.w, t.x + t.w)
    notes = max([edge, *(r.x + r.w for r in beside if r.x >= edge)])
    return notes + 25.0 if lane is Lane.OUTER else edge + 25.0
