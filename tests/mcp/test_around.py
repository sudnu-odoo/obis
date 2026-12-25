"""Where the notes around a picture go."""

import itertools

import pytest

from obis.excalidraw import Rect
from obis.mcp.plan.around import Item, Side, Spot, arrange, in_the_way

PICTURE = Rect(0.0, 0.0, 1400.0, 900.0)
NOTE = (300.0, 90.0)


def crowded(side: Side, count: int) -> list[Item]:
    """`count` neighbours too close together for their notes to be level with them."""
    if side in (Side.LEFT, Side.RIGHT):
        areas = [Rect(500.0, 200.0 + 40.0 * n, 300.0, 24.0) for n in range(count)]
    else:
        areas = [Rect(200.0 + 90.0 * n, 100.0, 70.0, 24.0) for n in range(count)]
    return [Item(area, NOTE, side) for area in areas]


@pytest.mark.parametrize("side", list(Side))
def test_crowded_notes_stay_off_the_picture_and_out_of_each_other_s_way(side: Side) -> None:
    spots = arrange(crowded(side, 6), PICTURE)
    assert not any(s.text.intersects(PICTURE) for s in spots)
    assert not any(in_the_way(a, b) for a, b in itertools.combinations(spots, 2))


def test_a_lone_note_is_level_with_its_field_and_its_arrow_is_straight() -> None:
    [spot] = arrange([Item(Rect(500.0, 200.0, 300.0, 24.0), NOTE, Side.RIGHT)], PICTURE)
    assert spot.text.center()[1] == 212.0
    assert len(spot.path) == 2


def test_an_arrow_blocked_by_another_box_bends_around_it() -> None:
    far = Item(Rect(900.0, 200.0, 200.0, 24.0), (300.0, 10.0), Side.LEFT)
    near = Item(Rect(100.0, 200.0, 200.0, 40.0), (300.0, 10.0), Side.LEFT)
    spots = arrange([far, near], PICTURE)
    assert max(len(s.path) for s in spots) == 3


def test_a_note_about_the_whole_picture_has_no_arrow() -> None:
    [spot] = arrange([Item(None, NOTE, Side.RIGHT)], PICTURE)
    assert spot.path == ()
    assert spot.text.x > PICTURE.right()


def test_an_arrow_through_a_note_is_in_the_way() -> None:
    note = Spot(Rect(0.0, 0.0, 100.0, 100.0))
    through = Spot(Rect(300.0, 0.0, 50.0, 50.0), ((-50.0, 50.0), (290.0, 50.0)))
    assert in_the_way(note, through)
