"""Approximate text measuring; Excalidraw re-measures exactly when it renders."""

import math

FONT_SIZE = 20.0
LINE_HEIGHT = 1.25
# Average glyph width relative to the font size for the hand-drawn font, on the generous
# side: the UI re-measures with the real font, an overestimate only adds space.
CHAR_WIDTH = 0.62


def measure(text: str, font_size: float) -> tuple[float, float]:
    """Width and height of (already wrapped) text."""
    lines = text.split("\n")
    longest = max(len(line) for line in lines)
    return (
        float(math.ceil(max(longest, 1) * font_size * CHAR_WIDTH)),
        float(math.ceil(len(lines) * font_size * LINE_HEIGHT)),
    )


def wrap(text: str, max_width: float, font_size: float) -> str:
    """Wrap words so no line is wider than `max_width` (long words are kept whole)."""
    max_chars = max(math.floor(max_width / (font_size * CHAR_WIDTH)), 1)
    return "\n".join(_wrap_line(paragraph, max_chars) for paragraph in text.split("\n"))


def _wrap_line(line: str, max_chars: int) -> str:
    out: list[str] = []
    current = ""
    for word in line.split():
        if current and len(current) + 1 + len(word) > max_chars:
            out.append(current)
            current = ""
        current = f"{current} {word}" if current else word
    out.append(current)
    return "\n".join(out)
