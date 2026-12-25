"""Lines, boxes and arrows on the canvas."""

import itertools
from collections.abc import Sequence

from obis.excalidraw import Rect

Point = tuple[float, float]
Path = Sequence[Point]

Segment = tuple[Point, Point]
"""A straight line on the canvas, from one point to another."""

CLEARANCE = 4.0
"""Room kept around a text or note an arrow must not touch."""

_STEPS = tuple(i / 50.0 for i in range(1, 50))


def crosses(a: Point, b: Point, r: Rect, margin: float) -> bool:
    """Whether the straight line a-b passes through the box grown by `margin`."""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    left, right = r.x - margin, r.x + r.w + margin
    top, bottom = r.y - margin, r.y + r.h + margin
    if max(ax, b[0]) <= left or min(ax, b[0]) >= right:
        return False
    if max(ay, b[1]) <= top or min(ay, b[1]) >= bottom:
        return False
    for t in _STEPS:
        x, y = ax + dx * t, ay + dy * t
        if left < x < right and top < y < bottom:
            return True
    return False


def enters(a: Point, b: Point, r: Rect, margin: float) -> bool:
    """Like `crosses`, exact and fast: the part of a-b inside the grown box is found by
    cutting the line at each of its sides."""
    start, end = 0.0, 1.0
    for at, step, low, high in (
        (a[0], b[0] - a[0], r.x - margin, r.right() + margin),
        (a[1], b[1] - a[1], r.y - margin, r.bottom() + margin),
    ):
        if step == 0.0:
            if not low < at < high:
                return False
            continue
        one, other = (low - at) / step, (high - at) / step
        start, end = max(start, min(one, other)), min(end, max(one, other))
        if start >= end:
            return False
    return True


def overlapping_arrows(arrows: Sequence[Path]) -> list[tuple[int, int]]:
    """Pairs of arrows (given as their points) that run along each other on the same
    line for a while, so a reader cannot tell them apart. Crossing is fine."""
    every = [_runs(points) for points in arrows]
    found = []
    for i, mine in enumerate(every):
        for j in range(i + 1, len(every)):
            if any(_along(a, b) for a in mine for b in every[j]):
                found.append((i, j))
    return found


Run = tuple[bool, float, float, float]


def _runs(points: Path) -> list[Run]:
    """Straight runs: (vertical?, the fixed coordinate, from, to)."""
    out = []
    for a, b in itertools.pairwise(points):
        if abs(a[0] - b[0]) < 0.5:
            out.append((True, a[0], min(a[1], b[1]), max(a[1], b[1])))
        elif abs(a[1] - b[1]) < 0.5:
            out.append((False, a[1], min(a[0], b[0]), max(a[0], b[0])))
    return out


def _along(a: Run, b: Run) -> bool:
    return a[0] == b[0] and abs(a[1] - b[1]) < 8.0 and min(a[3], b[3]) - max(a[2], b[2]) > 20.0


def crossing_arrows(arrows: Sequence[Path]) -> list[tuple[int, int]]:
    """Pairs of arrows (given as their points) that cross each other."""
    legs = [list(itertools.pairwise(points)) for points in arrows]
    found = []
    for i, mine in enumerate(legs):
        for j in range(i + 1, len(legs)):
            if any_cross(mine, legs[j]):
                found.append((i, j))
    return found


def any_cross(first: Sequence[Segment], second: Sequence[Segment]) -> bool:
    """Whether a leg of `first` crosses a leg of `second`."""
    return any(_cross(a, b, c, d) for a, b in first for c, d in second)


def _turn(p: Point, q: Point, r: Point) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    return _turn(a, b, c) * _turn(a, b, d) < -1e-6 and _turn(c, d, a) * _turn(c, d, b) < -1e-6
