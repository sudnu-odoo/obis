"""Where the notes around a screenshot go, and the arrow from each outlined thing to its
note. Fields get their note left or right, level with them; header buttons above and table
columns below, at different heights so every arrow stays short and straight."""

import itertools
import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from enum import Enum

from obis.excalidraw import Rect

from .geometry import Point, Segment, any_cross, enters


class Side(Enum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


@dataclass(frozen=True, slots=True)
class Item:
    """A note to place: the outlined box it is about (none for a note on the whole
    screen), its size and its side."""

    area: Rect | None
    size: tuple[float, float]
    side: Side


@dataclass(frozen=True, slots=True)
class Spot:
    """Where a note goes, and its arrow: from the outline's edge to the note's."""

    text: Rect
    path: tuple[Point, ...] = ()

    def legs(self) -> list[Segment]:
        return list(itertools.pairwise(self.path))


OUT = 90.0
"""From the picture to the notes beside it, when they are level with their fields."""
MAX_OUT = 230.0
"""The same for a tall stack of notes: more room, so its arrows are not steep."""
STACK_GAP = 18.0
ARROW_GAP = 8.0
"""From an arrow's end to its note."""

_FIRST_ROW = 46.0
"""From the picture to the nearest note above or below it."""
_DROPS = (*(26.0 * n for n in range(20)), *(520.0 + 70.0 * n for n in range(14)))
"""How much lower than that a note may go: finely near the picture, coarsely far away."""
_ALONG = (0.05, 0.3, 0.5, 0.7, 0.95)
"""How far along its note an arrow may end, from the note's left."""
_SLANTS = (0.0, -90.0, 90.0, -200.0, 200.0, -320.0, 320.0, -460.0, 460.0)
_CONFLICT = 3000.0
"""What two notes in each other's way cost, in arrow length."""
_SWEEPS = 5
_CLEAR = 12.0
_TOO_NEAR = 30.0


def arrange(items: Sequence[Item], picture: Rect) -> list[Spot]:
    """A spot for each item, in the items' order."""
    spots: dict[int, Spot] = {}
    for side in (Side.LEFT, Side.RIGHT):
        spots.update(_beside(_on(items, side), picture, side))
    for side in (Side.TOP, Side.BOTTOM):
        spots.update(_in_rows(_on(items, side), picture, side, list(spots.values())))
    return [spots[i] for i in range(len(items))]


def _on(items: Sequence[Item], side: Side) -> dict[int, Item]:
    return {i: item for i, item in enumerate(items) if item.side is side}


# Left and right


def _beside(items: dict[int, Item], picture: Rect, side: Side) -> dict[int, Spot]:
    """One column of notes in the order of their fields, each as level with its own as the
    others allow."""
    about = sorted(
        ((i, item, item.area) for i, item in items.items() if item.area is not None),
        key=lambda placed: placed[2].center()[1],
    )
    wanted = [area.center()[1] - item.size[1] / 2.0 for _, item, area in about]
    tops = _stacked(wanted, [item.size[1] for _, item, _ in about])
    drift = max((abs(a - b) for a, b in zip(tops, wanted, strict=True)), default=0.0)
    out = min(max(OUT, drift * 0.6), MAX_OUT)
    boxes = [area for _, _, area in about]
    texts = [
        _beside_picture(item.size, top, picture, side, out)
        for (_, item, _), top in zip(about, tops, strict=True)
    ]
    straight = [_straight(area, text, side) for area, text in zip(boxes, texts, strict=True)]
    spots = {}
    for (i, _, area), text, path in zip(about, texts, straight, strict=True):
        blocked = any(enters(*path, b, 0.0) for b in boxes if b is not area)
        crossing = any(any_cross([path], [other]) for other in straight if other is not path)
        way = _bent(path, boxes, side) if blocked or crossing else path
        spots[i] = Spot(text, way)
    below = max((s.text.bottom() + STACK_GAP for s in spots.values()), default=picture.y)
    for i, item in items.items():
        if item.area is None:
            spots[i] = Spot(_beside_picture(item.size, below, picture, side, out))
            below = spots[i].text.bottom() + STACK_GAP
    return spots


def _beside_picture(
    size: tuple[float, float], top: float, picture: Rect, side: Side, out: float
) -> Rect:
    x = picture.x - out - size[0] if side is Side.LEFT else picture.right() + out
    return Rect(x, top, *size)


def _stacked(wanted: Sequence[float], heights: Sequence[float]) -> list[float]:
    """The tops nearest to the wanted ones that keep the order and never overlap: notes
    in each other's way share the shift, half up and half down."""
    offsets = [0.0, *itertools.accumulate(h + STACK_GAP for h in heights)]
    blocks: list[tuple[float, int]] = []
    for want, offset in zip(wanted, offsets, strict=False):
        mean, count = want - offset, 1
        while blocks and blocks[-1][0] > mean:
            before, many = blocks.pop()
            mean = (before * many + mean * count) / (many + count)
            count += many
        blocks.append((mean, count))
    level = [mean for mean, count in blocks for _ in range(count)]
    return [base + offset for base, offset in zip(level, offsets, strict=False)]


def _straight(area: Rect, text: Rect, side: Side) -> Segment:
    left = side is Side.LEFT
    return (
        (area.x if left else area.right(), area.center()[1]),
        (text.right() + ARROW_GAP if left else text.x - ARROW_GAP, text.center()[1]),
    )


def _bent(path: Segment, boxes: Sequence[Rect], side: Side) -> tuple[Point, ...]:
    """Level past the other outlined boxes first, then to the note."""
    start, end = path
    if side is Side.LEFT:
        turn = min(b.x for b in boxes) - 14.0
    else:
        turn = max(b.right() for b in boxes) + 14.0
    return (start, (turn, start[1]), end)


# Above and below


def _in_rows(
    items: dict[int, Item], picture: Rect, side: Side, taken: Sequence[Spot]
) -> dict[int, Spot]:
    """Notes above are the mirror image of notes below."""
    if side is Side.BOTTOM:
        return _below(items, picture, taken)
    upside_down = {
        i: replace(item, area=_mirrored(item.area) if item.area else None)
        for i, item in items.items()
    }
    placed = _below(upside_down, _mirrored(picture), [_mirrored_spot(s) for s in taken])
    return {i: _mirrored_spot(s) for i, s in placed.items()}


def _mirrored(r: Rect) -> Rect:
    return Rect(r.x, -r.bottom(), r.w, r.h)


def _mirrored_spot(s: Spot) -> Spot:
    return Spot(_mirrored(s.text), tuple((x, -y) for x, y in s.path))


def _below(items: dict[int, Item], picture: Rect, taken: Sequence[Spot]) -> dict[int, Spot]:
    """Several first guesses (one staircase, notes on a few rows in turn, a fan) are each
    improved note by note; the one with the shortest arrows and no conflict wins."""
    order = sorted(items, key=lambda i: _middle(items[i], picture))
    if not order:
        return {}
    choices = [sorted(_choices(items[i], picture), key=lambda choice: choice[0]) for i in order]
    best = min(
        (_improved(guess, choices, taken) for guess in _guesses(items, order, picture)),
        key=lambda result: result[0],
    )
    return dict(zip(order, best[1], strict=True))


def _middle(item: Item, picture: Rect) -> float:
    return (item.area or picture).center()[0]


_Choice = tuple[float, Spot]
"""A place a note may take, with its arrow's length."""


def _choices(item: Item, picture: Rect) -> Iterator[_Choice]:
    width = (item.area or picture).w
    leaves = [(0.0, slant) for slant in _SLANTS] + [(-0.3, 0.0), (0.3, 0.0)]
    for (off, slant), along, drop in itertools.product(leaves, _ALONG, _DROPS):
        x = _middle(item, picture) + off * width + slant - along * item.size[0]
        yield _measured(item, picture, x, drop, off)


def _measured(item: Item, picture: Rect, x: float, drop: float, off: float = 0.0) -> _Choice:
    """The note at `x`, `drop` below the nearest row; its arrow leaves the outline `off`
    its middle (a part of its width)."""
    area = item.area or picture
    text = Rect(x, picture.bottom() + _FIRST_ROW + drop, *item.size)
    start = (area.center()[0] + off * area.w, area.bottom())
    end = (min(max(start[0], x + 14.0), text.right() - 14.0), text.y - ARROW_GAP)
    return math.dist(start, end), Spot(text, (start, end))


def _guesses(
    items: dict[int, Item], order: Sequence[int], picture: Rect
) -> Iterator[list[_Choice]]:
    middles = [_middle(items[i], picture) for i in order]
    # Two buttons above one another: the second arrow leaves more to the right.
    offs = [0.0] + [0.3 if b - a < _TOO_NEAR else 0.0 for a, b in itertools.pairwise(middles)]

    def guess(drops: Sequence[float], along: Sequence[float]) -> list[_Choice]:
        placed = zip(order, middles, offs, drops, along, strict=True)
        return [
            _measured(
                items[i],
                picture,
                middle + off * (items[i].area or picture).w - part * items[i].size[0],
                drop,
                off,
            )
            for i, middle, off, drop, part in placed
        ]

    count = len(order)
    heights = [items[i].size[1] + STACK_GAP for i in order]
    down = [0.0, *itertools.accumulate(heights)][:-1]
    up = [sum(heights[n + 1 :]) for n in range(count)]
    # Staircases: down to one side, or from both sides to the middle with the notes
    # reaching outwards. No arrow has a note in its way.
    yield guess(down, [1.0] * count)
    yield guess(up, [0.0] * count)
    yield guess(
        [min(pair) for pair in zip(down, up, strict=True)],
        [1.0 if a <= b else 0.0 for a, b in zip(down, up, strict=True)],
    )
    # Fans: the notes next to each other on two or three rows, wider than what they are
    # about, so the arrows open up like a hand.
    for rows in (2, 3):
        widths = [items[i].size[0] + STACK_GAP for i in order]
        room = [width / rows for width in widths]
        x = sum(middles) / count - sum(room) / 2.0
        starts = [x + before for before in [0.0, *itertools.accumulate(room)][:-1]]
        yield [
            _measured(items[i], picture, start, (n % rows) * max(heights))
            for n, (i, start) in enumerate(zip(order, starts, strict=True))
        ]
    for rows in (2, 3, 4):
        yield guess([(n % rows) * max(heights) for n in range(count)], [0.5] * count)


def _improved(
    guess: list[_Choice], choices: Sequence[Sequence[_Choice]], taken: Sequence[Spot]
) -> tuple[float, list[Spot]]:
    now = list(guess)

    def cost(n: int, choice: _Choice, limit: float = math.inf) -> float:
        total = choice[0]
        others = (now[m][1] for m in range(len(now)) if m != n)
        for other in itertools.chain(others, taken):
            if in_the_way(choice[1], other):
                total += _CONFLICT
                if total >= limit:
                    break
        return total

    for _ in range(_SWEEPS):
        moved = False
        for n, mine in enumerate(choices):
            lowest, chosen = _cheapest(mine, now[n], lambda c, limit, n=n: cost(n, c, limit))
            if lowest < cost(n, now[n]) - 1.0:
                now[n], moved = chosen, True
        if not moved:
            break
    # Each conflict is counted from both of its notes; only the comparison matters.
    return sum(cost(n, choice) for n, choice in enumerate(now)), [spot for _, spot in now]


def _cheapest(
    choices: Sequence[_Choice], current: _Choice, cost: Callable[[_Choice, float], float]
) -> tuple[float, _Choice]:
    """`choices` come shortest arrow first: once an arrow alone costs more, none is
    better."""
    lowest, chosen = cost(current, math.inf), current
    for choice in choices:
        if choice[0] >= lowest:
            break
        found = cost(choice, lowest)
        if found < lowest:
            lowest, chosen = found, choice
    return lowest, chosen


def in_the_way(a: Spot, b: Spot) -> bool:
    """Whether two notes overlap, an arrow runs through the other's note, or their arrows
    cross."""
    if _far_apart(a, b):
        return False
    if a.text.grow(_CLEAR).intersects(b.text):
        return True
    mine, theirs = a.legs(), b.legs()
    return (
        any(enters(p, q, b.text, _CLEAR) for p, q in mine)
        or any(enters(p, q, a.text, _CLEAR) for p, q in theirs)
        or any_cross(mine, theirs)
    )


def _far_apart(a: Spot, b: Spot) -> bool:
    ax, bx = [x for x, _ in a.path], [x for x, _ in b.path]
    return max([a.text.right(), *ax]) + _CLEAR < min([b.text.x, *bx]) or max(
        [b.text.right(), *bx]
    ) + _CLEAR < min([a.text.x, *ax])
