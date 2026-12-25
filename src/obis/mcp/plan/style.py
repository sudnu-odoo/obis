"""Sizes, gaps and colours of a built spec."""

from obis.excalidraw import Color, Placement

AREA_TITLE = 72.0
TITLE = 72.0
HEADING = 40.0
LABEL = 24.0
BODY = 20.0
SMALL = 16.0

SCALE = 1400.0 / 1440.0
"""Canvas units per screenshot pixel: the same for every picture, so a wide table is
drawn wide instead of small."""
SIDE_SCREEN_WIDTH = 1000.0
"""Pictures of a section put side by side are at most this wide."""

WIDE_NOTE = 440.0
"""A longer line of a note beside a picture is wrapped."""
NARROW_NOTE = 290.0
"""The same above and below one, where notes stand next to each other."""
WIDE_THING = 0.55
"""Part of the picture's width from which something is as wide as the picture."""

AREA_GAP = 320.0
SECTION_GAP = 140.0
BLOCK_GAP = 110.0
LINE_GAP = 14.0
PANEL_PADDING = 60.0

HEAD_COLOR = Color.PURPLE
PALETTE = (Color.RED, Color.BLUE, Color.GREEN)
"""Colours carry no meaning: each outline, its arrow and its note take the next one, so
neighbours differ. Purple is for headings, orange for conditions and cases."""


def at(x: float, y: float) -> Placement:
    return Placement(x, y)
