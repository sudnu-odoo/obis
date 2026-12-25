from obis.excalidraw.text import FONT_SIZE, measure, wrap


def test_wraps_at_word_boundaries() -> None:
    room = measure("aaa bbb", FONT_SIZE)[0] + 1.0
    assert wrap("aaa bbb ccc", room, FONT_SIZE) == "aaa bbb\nccc"
    assert wrap("short", 1000.0, FONT_SIZE) == "short"
    assert wrap("one\ntwo", 1000.0, FONT_SIZE) == "one\ntwo"


def test_measures_lines() -> None:
    w1, h1 = measure("abc", FONT_SIZE)
    w2, h2 = measure("abc\nabcdef", FONT_SIZE)
    assert w2 > w1
    assert h2 == h1 * 2.0


def test_narrow_letters_take_less_room_than_wide_ones() -> None:
    assert measure("illi", FONT_SIZE)[0] < measure("WMMW", FONT_SIZE)[0]
