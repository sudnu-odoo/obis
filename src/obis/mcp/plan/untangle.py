"""Notes placed so that no arrow crosses another. Each note first goes to the side that
suits what it is about; where arrows still cross, some of them change sides."""

import itertools
from collections.abc import Sequence
from dataclasses import replace

from obis.excalidraw import Rect, measure

from .around import Item, Side, Spot, arrange
from .geometry import any_cross, enters
from .notes import About
from .style import BODY

_OPPOSITE = {
    Side.LEFT: Side.RIGHT,
    Side.RIGHT: Side.LEFT,
    Side.TOP: Side.BOTTOM,
    Side.BOTTOM: Side.TOP,
}


def untangled(notes: Sequence[About], picture: Rect) -> tuple[list[About], list[Spot]]:
    """The notes, some on another side, and where each goes."""
    best = list(notes)
    spots = _arranged(best, picture)
    tangled = _tangled(best, spots)
    while tangled:
        choices = []
        for i in sorted({i for pair in tangled for i in pair}):
            turned = [*best]
            turned[i] = replace(best[i], side=_OPPOSITE[best[i].side])
            placed = _arranged(turned, picture)
            choices.append((len(_tangled(turned, placed)), _reach(placed), turned, placed))
        fewest = min(choices, key=lambda choice: choice[:2])
        if fewest[0] >= len(tangled):
            break
        _, _, best, spots = fewest
        tangled = _tangled(best, spots)
    return best, spots


def _arranged(notes: Sequence[About], picture: Rect) -> list[Spot]:
    items = [Item(n.area, measure(n.text.shown(n.side), BODY), n.side) for n in notes]
    return arrange(items, picture)


def _tangled(notes: Sequence[About], spots: Sequence[Spot]) -> list[tuple[int, int]]:
    """Pairs of notes whose arrows cross, or one runs through what the other is about."""
    return [
        (i, j)
        for i, j in itertools.combinations(range(len(spots)), 2)
        if any_cross(spots[i].legs(), spots[j].legs())
        or _through(spots[i], notes[j].area)
        or _through(spots[j], notes[i].area)
    ]


def _through(spot: Spot, area: Rect | None) -> bool:
    return area is not None and any(enters(*leg, area, -2.0) for leg in spot.legs())


def _reach(spots: Sequence[Spot]) -> float:
    """How far the notes spread, to choose between equals."""
    return sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for spot in spots for a, b in spot.legs())
