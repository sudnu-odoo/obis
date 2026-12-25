"""Text measuring close to the real font; Excalidraw re-measures exactly when it renders."""

import math

FONT_SIZE = 20.0
LINE_HEIGHT = 1.25
FONT_FAMILY = 6
"""Nunito, Excalidraw's plain font: easier to read in small notes than the hand-drawn one."""

_NARROW = frozenset(" .,:;'|!iIjlt()[]frJ-/")
_WIDE = frozenset("mwMW%@&")
_BROAD = frozenset('=+<>#"')
_SLACK = 1.02
"""Widths below are averages: a little room so a text is never wider than measured."""


def _char_width(c: str) -> float:
    """A glyph's width relative to the font size, fitted on real drawings."""
    if c in _NARROW:
        return 0.31
    if c in _WIDE:
        return 0.89
    if c.isupper() or c in _BROAD:
        return 0.65
    return 0.54


def width(line: str, font_size: float) -> float:
    """How wide one line is drawn."""
    return sum(map(_char_width, line)) * font_size * _SLACK


def measure(text: str, font_size: float) -> tuple[float, float]:
    """Width and height of (already wrapped) text."""
    lines = text.split("\n")
    return (
        float(math.ceil(max(font_size * 0.5, *(width(line, font_size) for line in lines)))),
        float(math.ceil(len(lines) * font_size * LINE_HEIGHT)),
    )


def wrap(text: str, max_width: float, font_size: float) -> str:
    """Wrap words so no line is wider than `max_width` (long words are kept whole)."""
    return "\n".join(_wrap_line(line, max_width, font_size) for line in text.split("\n"))


def _wrap_line(line: str, max_width: float, font_size: float) -> str:
    out: list[str] = []
    current = ""
    for word in line.split():
        longer = f"{current} {word}" if current else word
        if current and width(longer, font_size) > max_width:
            out.append(current)
            longer = word
        current = longer
    out.append(current)
    return "\n".join(out)
