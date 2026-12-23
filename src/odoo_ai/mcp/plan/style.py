"""Sizes, gaps and colours of a built spec."""

from odoo_ai.excalidraw import Color, Placement

TITLE = 36.0
HEADING = 28.0
BODY = 20.0
SMALL = 16.0
LINE = BODY * 1.25
SCREEN_WIDTH = 1400.0
SIDE_SCREEN_WIDTH = 1000.0

NOTES_GAP = 60.0
"""From a screenshot's right edge to its notes, and the notes' width."""

SECTION_GAP = 100.0
PANEL_PADDING = 30.0
BLOCK_GAP = 60.0

PALETTE = (Color.RED, Color.BLUE, Color.GREEN, Color.PURPLE)
"""Colours carry no meaning: each element (its outline, arrow and note) takes the next
one, so neighbours differ. Orange is kept for conditions and cases."""


def at(x: float, y: float) -> Placement:
    return Placement(x, y)
