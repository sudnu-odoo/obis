"""The layout pass: title, sections and screens with their notes, top to bottom."""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from odoo_ai.excalidraw import Color, OnImage, Rect, Scene, png_size
from odoo_ai.mcp import anchors
from odoo_ai.mcp.anchors import OfKind, Row
from odoo_ai.mcp.errors import ToolError, error_text
from odoo_ai.mcp.proto import can_make
from odoo_ai.mcp.shots import Element, Kind, PopupFailed

from .check import LayoutCheck, arrow_points
from .geometry import Point, Segment
from .links import Lane, LinkRouting, Margin
from .notes import (
    NoteRequest,
    Placed,
    Side,
    button_note,
    dialog_around,
    field_note,
    free_spot,
    spill_crowded_top_notes,
    spilled_note_ys,
)
from .prepare import proto_name
from .schema import FieldPlace, NewField, Screen, Section, ShotData, SpecPlan
from .style import (
    BLOCK_GAP,
    BODY,
    HEADING,
    LINE,
    NOTES_GAP,
    PALETTE,
    PANEL_PADDING,
    SCREEN_WIDTH,
    SECTION_GAP,
    SIDE_SCREEN_WIDTH,
    SMALL,
    TITLE,
    at,
)


@dataclass(slots=True)
class Hints:
    """What a first layout pass learns, for the real one: how far right each stacked
    screen goes (the widest left column of its section), where each link enters or
    leaves a screen (notes keep clear of those spots), and the side each link took."""

    left: dict[str, float] = field(default_factory=dict)
    """Screen name -> width kept for notes on its left."""
    legs: dict[str, list[tuple[Side, float]]] = field(default_factory=dict)
    """Screen name -> (side, y on the screenshot in canvas units from its top)."""
    sides: dict[int, tuple[Margin, Lane]] = field(default_factory=dict)
    """Link index -> the margin and lane it runs down."""


@dataclass(frozen=True, slots=True)
class Shown:
    """A screenshot as placed: its image element, where it is on the canvas, and its
    map."""

    image: str
    rect: Rect
    map: Sequence[Element]


def screens(plan: SpecPlan) -> list[Screen]:
    """Every screen of the plan, in order."""
    return [sc for s in plan.sections for sc in s.screens]


def draw(
    scene: Scene, plan: SpecPlan, shots: Mapping[str, ShotData], hints: Hints, top: float
) -> tuple["Builder", float]:
    """Lay the spec out on the scene: title, context, sections, links. Returns the
    builder (to finish and check) and the y under the last section."""
    b = Builder(scene, hints, _new_models(plan))
    y = b.text(plan.title, 0.0, top, TITLE, None) + 12.0
    y = b.text(plan.need, 0.0, y, BODY, None) + 24.0
    if plan.context:
        y = b.text("Business context", 0.0, y, HEADING, None) + 12.0
        y = b.text("\n".join(plan.context), 0.0, y, BODY, None)
    framed = len(plan.sections) > 1
    for n, section in enumerate(plan.sections, start=1):
        y = b.section(n, section, y + SECTION_GAP, shots, framed)
    names = [sc.name for sc in screens(plan)]

    def at_screen(name: str) -> int:
        return names.index(name) if name in names else 0

    order = sorted(
        range(len(plan.links)),
        key=lambda i: abs(at_screen(plan.links[i].from_) - at_screen(plan.links[i].to)),
    )
    for i in order:
        b.link(i, plan.links[i], shots)
    return b, y


def _new_models(plan: SpecPlan) -> dict[str, str]:
    """New models: prototype name -> how the spec names it."""
    if plan.prototype is None:
        return {}
    return {m.model: f"[NEW] {m.label} ({m.technical or m.model})" for m in plan.prototype.models}


class Builder(LinkRouting, LayoutCheck):
    def __init__(self, scene: Scene, hints: Hints, new_models: dict[str, str]) -> None:
        self.scene = scene
        self.made: list[str] = []
        self.images: dict[str, str] = {}
        """Screen name -> its image element."""
        self.warnings: list[str] = []
        self.painted = 0
        """How many elements took a colour so far."""
        self.missing: list[str] = []
        """New things that are not on their screenshot: the build stops on them."""
        self.placed_inside: list[str] = []
        """Notes put on purpose inside a screenshot's empty space."""
        self.new_models = new_models
        self.lanes: list[tuple[float, float, float]] = []
        """Vertical runs taken by link arrows, (x, y_top, y_bottom): the next link takes
        its own lane so arrows never run on top of each other."""
        self.ports: list[Point] = []
        """Points where link arrows start or end, so two links on one element leave it
        apart."""
        self.rows: list[tuple[float, float, float]] = []
        """Where notes' arrows end: a link entering the same screen keeps off their
        height, so it does not run into them."""
        self.hints = hints
        """From the first pass (empty during it)."""
        self.learnt = Hints()
        """What this pass learns, for the next."""

    def next_color(self) -> Color:
        """The colour of the next element."""
        self.painted += 1
        return PALETTE[(self.painted - 1) % len(PALETTE)]

    def text(self, content: str, x: float, y: float, size: float, color: Color | None) -> float:
        """Write text at (x, y); returns the y below it."""
        element_id = self.scene.add_text(content, at(x, y), size, color)
        self.made.append(element_id)
        return self.bottom(element_id)

    def bottom(self, element_id: str) -> float:
        r = self.scene.bounds([element_id])
        return 0.0 if r is None else r.y + r.h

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

    def section(
        self,
        n: int,
        section: Section,
        top: float,
        shots: Mapping[str, ShotData],
        framed: bool,
    ) -> float:
        first = len(self.made)
        y = self.text(f"{n}. {section.title}", 0.0, top, HEADING, None) + 12.0
        if section.note is not None:
            y = self.text(section.note, 0.0, y, BODY, Color.YELLOW) + 12.0
        if section.text:
            y = self.text("\n".join(section.text), 0.0, y, BODY, None) + 12.0
        y += 20.0
        x = 0.0
        width = SIDE_SCREEN_WIDTH if section.horizontal else SCREEN_WIDTH
        for screen in section.screens:
            shot = shots.get(screen.name)
            if shot is None:
                raise ToolError(f'There is no screenshot for screen "{screen.name}".')
            right, end = self.screen(screen, shot, x, y, width)
            if section.horizontal:
                x = right + BLOCK_GAP
            else:
                y = end + BLOCK_GAP
        r = self.scene.bounds(self.made[first:]) or Rect(0.0, top, 0.0, 0.0)
        if not framed:
            return r.y + r.h
        panel = self.scene.add_outline(
            Rect(
                r.x - PANEL_PADDING,
                r.y - PANEL_PADDING,
                r.w + 2.0 * PANEL_PADDING,
                r.h + 2.0 * PANEL_PADDING,
            )
        )
        self.made.append(panel)
        return r.y + r.h + PANEL_PADDING

    def screen(
        self, screen: Screen, shot: ShotData, x: float, y: float, width: float
    ) -> tuple[float, float]:
        first = len(self.made)
        pw, ph = (float(v) for v in png_size(shot.png))
        scale = width / pw
        notes = self.screen_notes(screen, shot, (pw, ph))
        spill_crowded_top_notes(notes, scale)
        own_left = max([0.0, *(n.width for n in notes if n.side == Side.LEFT)])
        self.learnt.left[screen.name] = own_left
        left_width = max(own_left, self.hints.left.get(screen.name, 0.0))
        ix = x + left_width + NOTES_GAP if left_width > 0.0 else x
        y = self.screen_heading(screen, ix, y)
        top_h = max([0.0, *(n.height for n in notes if n.side == Side.TOP)])
        iy = y + top_h + NOTES_GAP if top_h > 0.0 else y
        iy = max(iy, y + max(_spilled_height(notes, True), _spilled_height(notes, False)))
        image = self.scene.add_image(shot.png, at(ix, iy), width)
        self.scene.set_source(image, shot.path)
        self.made.append(image)
        self.images[screen.name] = image
        rect = self.scene.bounds([image])
        assert rect is not None
        notes.sort(key=Placed.order)
        layout = _NotesLayout(
            builder=self,
            screen=screen,
            shot=shot,
            notes=notes,
            shown=Shown(image, rect, shot.map),
            x=x,
            scale=scale,
            left_width=left_width,
        )
        bottom = layout.place_all()
        made = self.scene.bounds(self.made[first:])
        right = 0.0 if made is None else made.x + made.w
        return right, bottom

    def screen_notes(
        self, screen: Screen, shot: ShotData, size: tuple[float, float]
    ) -> list[Placed]:
        """What each note of a screen says and points at, in screenshot pixels: its new
        fields, its new buttons, then its own notes."""
        notes: list[Placed] = []
        for f in screen.new_fields:
            text, area = self.field_spot(screen, shot, f)
            request = NoteRequest(text, area, True, self.next_color(), None)
            notes.append(Placed.new(request, size))
        for nb in screen.new_buttons:
            area = _locate_or_none(shot.map, OfKind(Kind.BUTTON, nb.label))
            if area is None:
                self.missing.append(
                    f'{screen.name}: the new button "{nb.label}" is not on the screenshot '
                    "(check its `after` button and the screen's `model`)."
                )
            request = NoteRequest(button_note(nb), area, True, self.next_color(), None)
            notes.append(Placed.new(request, size))
        for n in screen.notes:
            area = None
            if n.anchor is not None:
                try:
                    area = anchors.locate(shot.map, anchors.parse_anchor(n.anchor))
                except ToolError as e:
                    self.warnings.append(f"{screen.name}: {error_text(e)}")
            outline = True if n.outline is None else n.outline
            request = NoteRequest("\n".join(n.lines), area, outline, self.next_color(), n.side)
            notes.append(Placed.new(request, size))
        return notes

    def screen_heading(self, screen: Screen, ix: float, y: float) -> float:
        """The case, caption and model above a screenshot; returns the y below them."""
        if screen.condition is not None:
            y = self.text(screen.condition, ix, y, BODY, Color.YELLOW) + 6.0
        if screen.caption is not None:
            y = self.text(screen.caption, ix, y, BODY, None) + 4.0
        if screen.model is not None:
            label = self.new_models.get(screen.model, f"Model: {screen.model}")
            y = self.text(label, ix, y, SMALL, Color.BLUE) + 6.0
        return y

    def failed_popup(self, screen: Screen, shot: ShotData, spot: Point) -> float | None:
        """A pop-up Odoo could not open, drawn at `spot` beside the screenshot instead
        (the top of the right column); returns the y below it."""
        failed = any(isinstance(p, PopupFailed) for p in shot.problems)
        popup = screen.scenario.popup if screen.scenario is not None else None
        if popup is None or not failed:
            return None
        px, py = spot
        buttons = "   ".join(f"[ {b} ]" for b in popup.buttons) if popup.buttons else "[ Ok ]"
        content = f"{popup.title}\n\n{popup.message}\n\n{buttons}"
        element_id = self.scene.add_text(content, at(px + 20.0, py + 20.0), BODY, None)
        self.made.append(element_id)
        r = self.scene.bounds([element_id]) or Rect()
        self.made.append(self.scene.add_outline(Rect(px, py, r.w + 40.0, r.h + 40.0)))
        return py + r.h + 40.0 + 24.0

    def note_pointer(
        self,
        n: Placed,
        element_id: str,
        *,
        side: Side,
        spot: Point,
        inside: bool,
        shown: Shown,
        bends: list[int],
    ) -> None:
        """The arrow from note `element_id`, placed at `spot` on `side`, to what it
        points at, and its outline. `bends` counts the arrows already bent in each side
        column ([right, left])."""
        a = n.area
        if a is None:
            return
        nx, ny = spot
        image = shown.image
        ix, iw = shown.rect.x, shown.rect.w
        edge = dialog_around(shown.map, a) or a
        if n.spilled:
            tx, ty = a.x + a.w / 2.0, a.y
        elif side == Side.TOP:
            tx, ty = a.x + a.w / 2.0, edge.y
        elif side == Side.BOTTOM:
            tx, ty = a.x + a.w / 2.0, edge.y + edge.h
        elif side == Side.LEFT:
            tx, ty = edge.x, a.y + a.h / 2.0
        else:
            tx, ty = edge.x + edge.w, a.y + a.h / 2.0
        tip = OnImage(image, tx, ty)
        tip_x, tip_y = self.on_image(image, tx, ty)
        first_line = ny + LINE / 2.0
        pushed = (
            not inside
            and not n.spilled
            and side in (Side.LEFT, Side.RIGHT)
            and abs(first_line - tip_y) > 12.0
        )
        via: list[Point] = []
        if pushed:
            col = 1 if side == Side.LEFT else 0
            k = float(bends[col])
            bends[col] += 1
            step = (NOTES_GAP - 16.0) / 6.0
            if side == Side.RIGHT:
                lane = max(nx - 8.0 - k * step, ix + iw + 6.0)
            else:
                lane = min(nx + n.width + 8.0 + k * step, ix - 6.0)
            via = [(lane, first_line), (lane, tip_y)]
        self.made.append(self.scene.add_pointer_via(element_id, via, tip, n.color))
        turn = via[0][1] if via else tip_y
        self.rows.append((tip_x, min(tip_y, turn), max(tip_y, turn)))
        if n.outline:
            corner = OnImage(image, a.x - 4.0, a.y - 4.0)
            self.made.append(self.scene.add_highlight(corner, (a.w + 8.0, a.h + 8.0), n.color))

    def field_spot(
        self, screen: Screen, shot: ShotData, new_field: NewField
    ) -> tuple[str, Rect | None]:
        """Where a new field is on the screenshot (its real place once prototyped, else
        the field it goes next to) and its note."""
        names = [new_field.technical, proto_name(new_field.technical)]
        wanted = [Row(n) for n in names] + [OfKind(Kind.COLUMN, n) for n in names]
        text = field_note(new_field)
        for anchor in wanted:
            real = _locate_or_none(shot.map, anchor)
            if real is not None:
                return text, real
        kind = re.split(r"[ (]", new_field.field_type)[0]
        if can_make(kind.lower()):
            self.missing.append(
                f'{screen.name}: the new field "{new_field.label}" is not on the screenshot '
                "(check its `near` field and the screen's `model`)."
            )
            return text, None
        try:
            near = _locate_near(shot.map, new_field.near)
        except ToolError as e:
            self.warnings.append(f"{screen.name}: new field {new_field.technical}: {error_text(e)}")
            return text, None
        place = "right of" if new_field.place == FieldPlace.RIGHT else "below"
        return f"{text}\n(goes {place} this field)", near

    def on_image(self, image: str, x: float, y: float) -> Point:
        return self.scene.resolve(OnImage(image, x, y))


def _locate_or_none(shot_map: Sequence[Element], anchor: anchors.Anchor) -> Rect | None:
    try:
        return anchors.locate(shot_map, anchor)
    except ToolError:
        return None


def _locate_near(shot_map: Sequence[Element], near: str) -> Rect:
    for anchor in (OfKind(Kind.FIELD, near), OfKind(Kind.LABEL, near)):
        found = _locate_or_none(shot_map, anchor)
        if found is not None:
            return found
    return anchors.locate(shot_map, anchors.parse_anchor(near))


def _spilled_height(notes: Sequence[Placed], left: bool) -> float:
    """Header notes moved to a side stack upward from the header: room kept for them
    so they never reach into the screen above."""
    return sum(n.height + 12.0 for n in notes if n.spilled and (n.side == Side.LEFT) == left)


class _NotesLayout:
    """Where each note of one screen goes: rows above and below, columns left and
    right, each in the order of what it points at so arrows do not cross."""

    def __init__(
        self,
        *,
        builder: Builder,
        screen: Screen,
        shot: ShotData,
        notes: list[Placed],
        shown: Shown,
        x: float,
        scale: float,
        left_width: float,
    ) -> None:
        self.b = builder
        self.screen = screen
        self.notes = notes
        self.shown = shown
        self.scale = scale
        self.left_width = left_width
        r = shown.rect
        self.ix, self.iy, self.iw, self.ih = r.x, r.y, r.w, r.h
        self.next_x = [x, x]
        self.free = [self.iy, self.iy]
        self.spill_y = spilled_note_ys(notes, self.iy, scale)
        self.bends = [0, 0]
        self.legs = list(builder.hints.legs.get(screen.name, []))
        below = builder.failed_popup(screen, shot, (self.ix + self.iw + NOTES_GAP, self.iy))
        if below is not None:
            self.free[0] = below
        self.bottom = self.iy + self.ih
        self.bottom_y = self.iy + self.ih + NOTES_GAP
        self.obstacles = [self.on_canvas(e.rect()) for e in shot.map if e.w > 0.0]
        self.taken: list[Rect] = []
        self.inside_arrows: list[Segment] = []
        self.corridors = [self._corridor(n) for n in notes]

    def on_canvas(self, a: Rect) -> Rect:
        s = self.scale
        return Rect(self.ix + a.x * s, self.iy + a.y * s, a.w * s, a.h * s)

    def _corridor(self, n: Placed) -> Rect | None:
        """Where the arrow of a side note will run (from its element out to the
        screenshot's edge): a note put inside the screenshot keeps out of it."""
        if n.area is None:
            return None
        e = self.on_canvas(n.area)
        if n.side == Side.RIGHT:
            return Rect(e.x + e.w, e.y, self.ix + self.iw - (e.x + e.w), e.h)
        if n.side == Side.LEFT:
            return Rect(self.ix, e.y, e.x - self.ix, e.h)
        return None

    def place_all(self) -> float:
        for i, n in enumerate(self.notes):
            self._place(i, n)
        return self.bottom

    def _place(self, i: int, n: Placed) -> None:
        c = n.center()
        cx, cy = (
            (0.0, 0.0) if c is None else (self.ix + c[0] * self.scale, self.iy + c[1] * self.scale)
        )
        crowded = n.area is not None and self._crowded(n.side, cy)
        others = [r for j, r in enumerate(self.corridors) if j != i and r is not None]
        inside = None
        if crowded and n.area is not None:
            inside = free_spot(
                self.on_canvas(n.area),
                (n.width, n.height),
                Rect(self.ix, self.iy, self.iw, self.ih),
                obstacles=[*self.obstacles, *others],
                taken=self.taken,
                arrows=self.inside_arrows,
                corridors=others,
            )
        side = self._side(n, inside, crowded, cy)
        if inside is not None:
            spot = inside[0]
            self._take_inside(n, spot, side)
        elif side in (Side.TOP, Side.BOTTOM):
            spot = self._in_row(n, side, cx)
        else:
            spot = self._in_column(i, n, side, cy)
        b = self.b
        element_id = b.scene.add_text(n.text, at(*spot), BODY, n.color)
        b.made.append(element_id)
        if inside is not None:
            b.placed_inside.append(element_id)
        self.bottom = max(self.bottom, b.bottom(element_id))
        b.note_pointer(
            n,
            element_id,
            side=side,
            spot=spot,
            inside=inside is not None,
            shown=self.shown,
            bends=self.bends,
        )

    def _crowded(self, side: Side, cy: float) -> bool:
        """When its side is crowded (the note would land far from what it points at),
        an empty spot inside the screenshot next to the element is better."""
        if side == Side.RIGHT:
            return self.free[0] - (cy - LINE / 2.0) > 60.0
        if side == Side.LEFT:
            return self.free[1] - (cy - LINE / 2.0) > 60.0
        return False

    def _side(self, n: Placed, inside: tuple[Point, Side] | None, crowded: bool, cy: float) -> Side:
        """Else the other side, when it has room level with the element (the left one
        only when it exists, so it never reaches into a neighbour screen)."""
        if inside is not None:
            return inside[1]

        def room(col: int) -> bool:
            return self.free[col] - (cy - LINE / 2.0) <= 60.0

        if n.side == Side.RIGHT and crowded and room(1) and n.width <= self.left_width:
            return Side.LEFT
        if n.side == Side.LEFT and crowded and room(0):
            return Side.RIGHT
        return n.side

    def _take_inside(self, n: Placed, spot: Point, side: Side) -> None:
        x, y = spot
        self.taken.append(Rect(x, y, n.width, n.height))
        if n.area is None:
            return
        e = self.on_canvas(n.area)
        if side == Side.RIGHT:
            tip = (e.x + e.w, e.y + e.h / 2.0)
        elif side == Side.LEFT:
            tip = (e.x, e.y + e.h / 2.0)
        elif side == Side.BOTTOM:
            tip = (e.x + e.w / 2.0, e.y + e.h)
        else:
            tip = (e.x + e.w / 2.0, e.y)
        self.inside_arrows.append(((x + n.width / 2.0, y + n.height / 2.0), tip))

    def _in_row(self, n: Placed, side: Side, cx: float) -> Point:
        row = 1 if side == Side.BOTTOM else 0
        nx = max(cx - n.width / 2.0, self.next_x[row])
        self.next_x[row] = nx + n.width + 30.0
        ny = self.iy - NOTES_GAP - n.height if row == 0 else self.bottom_y
        return nx, ny

    def _in_column(self, i: int, n: Placed, side: Side, cy: float) -> Point:
        col = 1 if side == Side.LEFT else 0
        if n.area is not None and n.spilled:
            ny = self.spill_y.get(i, self.iy + n.area.y * self.scale - n.height - 8.0)
        elif n.area is not None:
            ny = max(cy - LINE / 2.0, self.free[col])
        else:
            ny = self.free[col]
        ny = self._off_legs(side, ny, n.height)
        self.free[col] = max(self.free[col], ny + n.height + 16.0)
        nx = self.ix - NOTES_GAP - n.width if col == 1 else self.ix + self.iw + NOTES_GAP
        return nx, ny

    def _off_legs(self, side: Side, ny: float, height: float) -> float:
        """Off the spots where links enter this screen on this side."""
        ys = [self.iy + y for s, y in self.legs if s == side]
        while True:
            leg = next((y for y in ys if ny - 10.0 < y < ny + height + 10.0), None)
            if leg is None:
                return ny
            ny = leg + 12.0
