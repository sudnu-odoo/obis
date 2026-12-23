from odoo_ai.excalidraw.text import CHAR_WIDTH, FONT_SIZE, measure, wrap


def test_wraps_at_word_boundaries():
    assert wrap("aaa bbb ccc", 8.0 * FONT_SIZE * CHAR_WIDTH, FONT_SIZE) == "aaa bbb\nccc"
    assert wrap("short", 1000.0, FONT_SIZE) == "short"
    assert wrap("one\ntwo", 1000.0, FONT_SIZE) == "one\ntwo"


def test_measures_lines():
    w1, h1 = measure("abc", FONT_SIZE)
    w2, h2 = measure("abc\nabcdef", FONT_SIZE)
    assert w2 > w1
    assert h2 == h1 * 2.0
