"""The drawing: the big picture on top, then one column per menu or flow, side by side,
each with its sections and screens top to bottom; access rights and test cases last."""

import itertools
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from obis.excalidraw import Color, OnImage, Rect, Scene, measure, png_size
from obis.mcp import anchors
from obis.mcp.anchors import AnyKind, Found, OfKind, Row
from obis.mcp.errors import ToolError, error_text
from obis.mcp.proto import can_make
from obis.mcp.shots import Element, Kind, PopupFailed

from .around import Side, Spot
from .check import LayoutCheck, arrow_points
from .ending import EndingBlocks
from .geometry import Point
from .links import LinkRouting
from .notes import (
    About,
    NoteText,
    button_note,
    clear_of_fields,
    clear_of_neighbours,
    dialog_around,
    field_note,
    grouped,
    side_of,
    type_parts,
)
from .prepare import new_model_names, proto_name, tabs_of_new_fields
from .schema import FieldPlace, NewField, Note, Screen, Section, ShotData, SpecPlan
from .sight import find, find_new_field
from .style import (
    AREA_GAP,
    AREA_TITLE,
    BLOCK_GAP,
    BODY,
    HEAD_COLOR,
    HEADING,
    LABEL,
    LINE_GAP,
    PALETTE,
    PANEL_PADDING,
    SCALE,
    SECTION_GAP,
    SIDE_SCREEN_WIDTH,
    at,
)
from .untangle import untangled

OUTLINE = 4.0
"""Room between a field or button and its outline."""


@dataclass(frozen=True, slots=True)
class Laid:
    """A screen laid out around its picture, whose top left corner is (0, 0)."""

    screen: Screen
    shot: ShotData
    size: tuple[float, float]
    notes: list[About]
    spots: list[Spot]

    def around(self) -> Rect:
        """The box around the picture and its notes."""
        box = Rect(0.0, 0.0, *self.size)
        for spot in self.spots:
            box = box.union(spot.text)
        return box


def screens(plan: SpecPlan) -> list[Screen]:
    """Every screen of the plan, in order."""
    return [sc for s in plan.sections for sc in s.screens]


def draw(scene: Scene, plan: SpecPlan, shots: Mapping[str, ShotData]) -> "Builder":
    """Lay the spec out on the scene; returns the builder, to check it."""
    b = Builder(scene, plan, shots)
    y = b.opening(plan)
    x, bottom = 0.0, y
    areas = _areas(plan.sections)
    for title, sections in areas:
        box = b.area(title, sections, (x, y), framed=len(areas) > 1)
        x, bottom = box.right() + AREA_GAP, max(bottom, box.bottom())
    if plan.access or plan.tests:
        # Beside the columns when there are several; under a spec of one flow.
        b.ending(plan, (x, y) if len(areas) > 1 else (0.0, bottom + SECTION_GAP))
    for link in plan.links:
        b.link(link, shots)
    return b


def _areas(sections: Sequence[Section]) -> list[tuple[str | None, list[Section]]]:
    """The sections of each menu together, in the order the menus first come."""
    areas: dict[str | None, list[Section]] = {}
    menu: str | None = None
    for section in sections:
        menu = section.menu or menu
        areas.setdefault(menu, []).append(section)
    return list(areas.items())


class Builder(LinkRouting, LayoutCheck, EndingBlocks):
    def __init__(self, scene: Scene, plan: SpecPlan, shots: Mapping[str, ShotData]) -> None:
        self.scene = scene
        self.shots = shots
        self.made: list[str] = []
        self.images: dict[str, str] = {}
        """Screen name -> its image element."""
        self.warnings: list[str] = []
        self.missing: list[str] = []
        """New things that are not on their screenshot: the build stops on them."""
        models = plan.prototype.models if plan.prototype else []
        self.new_models = {m.model: f"{m.label} ({m.technical or m.model})" for m in models}
        self.line_models = new_model_names(plan.prototype)
        """What lines can be made of: the new models, by either name."""
        self.tabs = tabs_of_new_fields(plan)
        """The tab of each new field, by (model, field): one in a closed tab is pointed at
        by its tab."""
        self.lanes: list[tuple[float, float, float]] = []
        """Vertical runs taken by link arrows, (x, y_top, y_bottom): the next link takes
        its own lane so arrows never run on top of each other."""
        self.ports: list[Point] = []
        """Points where link arrows start or end, so two links on one element leave it
        apart."""
        self.rows: list[tuple[float, float, float]] = []
        """Where notes' arrows start: a link entering the same screen keeps off their
        height, so it does not run into them."""
        self._colors = itertools.cycle(PALETTE)

    def next_color(self) -> Color:
        """The colour of the next element."""
        return next(self._colors)

    def text(self, content: str, x: float, y: float, size: float, color: Color | None) -> float:
        """Write text at (x, y); returns the y below it."""
        element_id = self.scene.add_text(content, at(x, y), size, color)
        self.made.append(element_id)
        r = self.scene.bounds([element_id])
        return y if r is None else r.bottom()

    def made_elements(self) -> list[dict[str, Any]]:
        """The live elements made so far, in the drawing's order."""
        made = set(self.made)
        return [e for e in self.scene.live_elements() if e.get("id") in made]

    def made_arrows(self) -> Iterator[tuple[str, list[Point]]]:
        for e in self.made_elements():
            if e.get("type") == "arrow":
                yield e["id"], arrow_points(e)

    def text_rects(self) -> list[Rect]:
        """Where the texts made so far are."""
        rects = []
        for element_id in self.made:
            if self.scene.is_text(element_id):
                r = self.scene.bounds([element_id])
                if r is not None:
                    rects.append(r)
        return rects

    def on_image(self, image: str, x: float, y: float) -> Point:
        return self.scene.resolve(OnImage(image, x, y))

    # Columns, sections and screens

    def area(
        self, title: str | None, sections: Sequence[Section], corner: Point, *, framed: bool
    ) -> Rect:
        """One menu or flow; returns the box it takes. Its pictures line up on the widest
        notes at their left."""
        first = len(self.made)
        x, y = corner
        if framed:
            x, y = x + PANEL_PADDING, y + PANEL_PADDING
        if title is not None:
            y = self.text(title, x, y, AREA_TITLE, HEAD_COLOR) + 40.0
        laid = [(s, [self._laid(sc, s.horizontal) for sc in s.screens]) for s in sections]
        starts = [one for s, row in laid for one in (row[:1] if s.horizontal else row)]
        left = max((-one.around().x for one in starts), default=0.0)
        for n, (section, row) in enumerate(laid, start=1):
            y = self._section(f"{n}. {section.title}", section, row, (x, x + left, y))
            y += SECTION_GAP
        box = self.scene.bounds(self.made[first:]) or Rect(x, y, 0.0, 0.0)
        if not framed:
            return box
        panel = box.grow(PANEL_PADDING)
        self.made.append(self.scene.add_outline(panel))
        return panel

    def _section(
        self, title: str, section: Section, row: Sequence[Laid], place: tuple[float, float, float]
    ) -> float:
        """A section with its texts at `place`'s first x and its pictures at the second;
        returns the y below it."""
        text_x, x, y = place
        y = self.text(title, text_x, y, HEADING, HEAD_COLOR) + LINE_GAP
        if section.note is not None:
            y = self.text(section.note, text_x, y, BODY, Color.YELLOW) + LINE_GAP
        if section.text:
            y = self.text("\n".join(section.text), text_x, y, BODY, None) + LINE_GAP
        y += 20.0
        bottom = y
        for one in row:
            box = self._draw_screen(one, x, y)
            bottom = max(bottom, box.bottom())
            if section.horizontal:
                following = row[row.index(one) + 1 :]
                x = box.right() + BLOCK_GAP - (following[0].around().x if following else 0.0)
            else:
                y = box.bottom() + BLOCK_GAP
        return bottom

    def _laid(self, screen: Screen, side_by_side: bool) -> Laid:
        shot = self.shots.get(screen.name)
        if shot is None:
            raise ToolError(f'There is no screenshot for screen "{screen.name}".')
        width, height = (float(v) for v in png_size(shot.png))
        scale = min(SCALE, SIDE_SCREEN_WIDTH / width) if side_by_side else SCALE
        size = (width * scale, height * scale)
        about = clear_of_fields(list(self._abouts(screen, shot, (width, height), scale)))
        notes = grouped(clear_of_neighbours(about))
        notes, spots = untangled(notes, Rect(0.0, 0.0, *size))
        return Laid(screen, shot, size, notes, spots)

    def _draw_screen(self, laid: Laid, x: float, y: float) -> Rect:
        """The picture's left edge at `x`, everything below `y`; returns the box taken."""
        first = len(self.made)
        screen, around = laid.screen, laid.around()
        y = self._heading(screen, x, y) - around.y + (LINE_GAP if around.y < 0.0 else 0.0)
        image = self.scene.add_image(laid.shot.png, at(x, y), laid.size[0])
        self.scene.set_source(image, laid.shot.path)
        self.made.append(image)
        self.images[screen.name] = image
        for note, spot in zip(laid.notes, laid.spots, strict=True):
            self._draw_note(note, spot, (x, y))
        self._failed_popup(laid, (x + around.right() + BLOCK_GAP, y))
        return self.scene.bounds(self.made[first:]) or Rect(x, y, 0.0, 0.0)

    def _heading(self, screen: Screen, x: float, y: float) -> float:
        """The case, and what the picture shows, above it; returns the y below them."""
        if screen.condition is not None:
            y = self.text(screen.condition, x, y, LABEL, Color.YELLOW) + 6.0
        shown = self._shown_as(screen)
        if shown:
            y = self.text(shown, x, y, LABEL, HEAD_COLOR) + LINE_GAP
        return y

    def _shown_as(self, screen: Screen) -> str:
        """ "New model Contract (contract.project): form view"."""
        if screen.tab is not None:
            return screen.caption or f'Tab "{screen.tab}"'
        if screen.model is None:
            return screen.caption or ""
        new = self.new_models.get(screen.model)
        name = f"New model {new}" if new else f"Model {screen.model}"
        view = ""
        if screen.page.startswith("model:"):
            view = ": form view" if "/" in screen.page else ": list view"
        return f"{name}{view}" + (f" - {screen.caption}" if screen.caption else "")

    def _draw_note(self, note: About, spot: Spot, origin: Point) -> None:
        color = self.next_color() if note.area is not None else None
        ox, oy = origin
        text = self.scene.add_text(
            note.text.shown(note.side), at(spot.text.x + ox, spot.text.y + oy), BODY, color
        )
        self.made.append(text)
        if note.area is None or color is None:
            return
        path = [(x + ox, y + oy) for x, y in spot.path]
        a = note.area
        outline = self.scene.add_mark(Rect(a.x + ox, a.y + oy, a.w, a.h), color, note.outline)
        arrow = self.scene.add_connector(outline, path, text, color)
        self.made += [outline, arrow]
        self.rows.append((path[0][0], path[0][1], path[0][1]))

    def _failed_popup(self, laid: Laid, corner: Point) -> None:
        """A pop-up Odoo could not open, drawn beside the screenshot instead."""
        scenario = laid.screen.scenario
        popup = scenario.popup if scenario is not None else None
        if popup is None or not any(isinstance(p, PopupFailed) for p in laid.shot.problems):
            return
        x, y = corner
        buttons = "   ".join(f"[ {b} ]" for b in popup.buttons) if popup.buttons else "[ Ok ]"
        content = f"{popup.title}\n\n{popup.message}\n\n{buttons}"
        self.text(content, x + 20.0, y + 20.0, BODY, None)
        w, h = measure(content, BODY)
        self.made.append(self.scene.add_outline(Rect(x, y, w + 40.0, h + 40.0)))

    # What each note is about

    def _abouts(
        self, screen: Screen, shot: ShotData, picture: tuple[float, float], scale: float
    ) -> Iterator[About]:
        """The notes of a screen: its new fields, its new buttons, then its own."""
        for f in screen.new_fields:
            text, found = self._field_spot(screen, shot, f)
            if found is not None or not f.derived:
                yield _about(text, found, side_of(None, found, picture), shot, scale)
        for b in screen.new_buttons:
            found = find(shot.map, OfKind(Kind.BUTTON, b.label))
            if found is None:
                self.missing.append(
                    f'{screen.name}: the new button "{b.label}" is not on the screenshot '
                    "(check its `after` button, its `states` and the screen's `model`)."
                )
            yield _about(button_note(b), found, side_of(None, found, picture), shot, scale)
        for n in screen.notes:
            found = self._noted(screen, shot, n)
            about = _about(
                NoteText((), tuple(n.lines)), found, side_of(n.side, found, picture), shot, scale
            )
            yield About(about.text, about.area, about.side, n.outline is not False)

    def _noted(self, screen: Screen, shot: ShotData, note: Note) -> Found | None:
        if note.anchor is None:
            return None
        try:
            found = anchors.find(shot.map, anchors.parse_anchor(note.anchor))
            # A field is outlined with its label.
            row = Row(anchors.name_of(note.anchor))
            return (found.kind is Kind.FIELD and find(shot.map, row)) or found
        except ToolError as e:
            tab = self._closed_tab(screen, shot, anchors.name_of(note.anchor))
            if tab is None:
                self.warnings.append(f"{screen.name}: {error_text(e)}")
            return tab

    def _field_spot(
        self, screen: Screen, shot: ShotData, f: NewField
    ) -> tuple[NoteText, Found | None]:
        """A new field's note, and where the field is on the screenshot (its real place
        once prototyped, else the field it goes next to)."""
        text = field_note(f)
        name = proto_name(f.technical)
        kind, relation = type_parts(f.field_type)
        if kind == "one2many" and f.tab:
            tab = find(shot.map, OfKind(Kind.TAB, f.tab))
            if tab is not None:
                return NoteText((f'"{f.tab}"',), text.lines, "[New] Tab "), tab
        real = find_new_field(shot.map, f)
        if real is not None:
            return text, real
        tab = self._closed_tab(screen, shot, name)
        if tab is not None:
            return text, tab
        if f.derived:
            self.warnings.append(f'{screen.name}: "{f.label}" is not on its picture.')
            return text, None
        if can_make(kind) and (kind != "one2many" or relation in self.line_models):
            self.missing.append(
                f'{screen.name}: the new field "{f.label}" is not on the screenshot '
                f"(check its `near` field and the screen's `model`). {_there(shot.map)}"
            )
            return text, None
        return self._next_to(screen, shot, f, text)

    def _next_to(
        self, screen: Screen, shot: ShotData, f: NewField, text: NoteText
    ) -> tuple[NoteText, Found | None]:
        near = find(shot.map, Row(f.near)) or find(shot.map, AnyKind(f.near))
        if near is None:
            self.warnings.append(f'{screen.name}: "{f.near}" is not on the screenshot.')
            return text, None
        place = "right of" if f.place == FieldPlace.RIGHT else "below"
        return NoteText(text.names, (*text.lines, f"Goes {place} this field"), text.before), near

    def _closed_tab(self, screen: Screen, shot: ShotData, field_name: str) -> Found | None:
        """Where the tab holding a new field that is not on the open one is."""
        tab = self.tabs.get((screen.model or "", field_name))
        return None if tab is None else find(shot.map, OfKind(Kind.TAB, tab))


def _there(shot_map: Sequence[Element]) -> str:
    """What the page does show, to see at once that it is another one."""
    kinds = (Kind.FIELD, Kind.COLUMN, Kind.TAB)
    names = dict.fromkeys(e.name or e.text for e in shot_map if e.kind in kinds)
    return f"The page shows: {', '.join(list(names)[:30]) or 'no field or column'}."


def _about(text: NoteText, found: Found | None, side: Side, shot: ShotData, scale: float) -> About:
    if found is None:
        return About(text, None, side)
    if found.kind is Kind.COLUMN:
        # Whole columns stand next to each other: their outlines share a border.
        area = _scaled(found.rect, scale)
    else:
        area = _scaled(found.rect, scale).grow(OUTLINE)
    dialog = dialog_around(shot.map, found.rect)
    if dialog is not None:
        side = side if side in (Side.LEFT, Side.RIGHT) else Side.RIGHT
    return About(text, area, side)


def _scaled(r: Rect, scale: float) -> Rect:
    return Rect(r.x * scale, r.y * scale, r.w * scale, r.h * scale)
