"""What a note says and which side of the screenshot it goes."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from obis.excalidraw import Rect, wrap
from obis.mcp.anchors import Found
from obis.mcp.shots import Element, Kind

from .around import Side
from .schema import NewButton, NewField, NoteSide
from .style import BODY, NARROW_NOTE, WIDE_NOTE, WIDE_THING

_TOP = (Kind.BUTTON, Kind.STATUSBAR, Kind.STATUS, Kind.TAB)
_BOTTOM = (Kind.COLUMN, Kind.CELL)
_ALWAYS = ("always", "yes", "true")
_COPIED = re.compile(r"Auto fill from \[[^\]]+\]", re.IGNORECASE)
"""The field of the same name on another document: its type is told there, and all the
fields copied from it share one note."""
_NEAR = 30.0
"""Fields this close (canvas units) can share one outline."""


@dataclass(frozen=True, slots=True)
class NoteText:
    """A note: what it is about, then its rules. Fields with the same rules share one."""

    names: tuple[str, ...]
    lines: tuple[str, ...]
    before: str = ""
    """What stands before the names: '[New] ', '[New] Button '."""

    def shown(self, side: Side) -> str:
        head = self.before + ", ".join(self.names)
        rules = [f"- {line}" for line in self.lines] if self.before else list(self.lines)
        room = NARROW_NOTE if side in (Side.TOP, Side.BOTTOM) else WIDE_NOTE
        return wrap("\n".join([head, *rules] if head else rules), room, BODY)


@dataclass(frozen=True, slots=True)
class About:
    """A note with what it points at, in canvas units."""

    text: NoteText
    area: Rect | None
    side: Side
    outline: bool = True


def side_of(asked: NoteSide | None, found: Found | None, picture: tuple[float, float]) -> Side:
    """Buttons and statuses get their note above, table columns below, fields on the
    nearer side. `picture` is the screenshot's size, in the pixels of `found`."""
    if asked in (NoteSide.LEFT, NoteSide.RIGHT):
        return Side(asked.value)
    if found is None:
        return Side.RIGHT
    width, height = picture
    x, y = found.rect.center()
    if found.kind in _TOP and y < height / 2.0:
        return Side.TOP
    if found.kind in _BOTTOM:
        return Side.BOTTOM
    if found.rect.w > width * WIDE_THING:
        return Side.LEFT
    return Side.LEFT if x < width / 2.0 else Side.RIGHT


def clear_of_fields(notes: Sequence[About]) -> list[About]:
    """The columns of a table with noted fields under it get their notes above instead:
    below, their arrows would run through the fields'."""
    beside = [n.area for n in notes if n.area and n.side in (Side.LEFT, Side.RIGHT)]
    lowest = max((area.y for area in beside), default=0.0)
    return [
        replace(n, side=Side.TOP)
        if n.side is Side.BOTTOM and n.area and n.area.bottom() < lowest
        else n
        for n in notes
    ]


def clear_of_neighbours(notes: Sequence[About]) -> list[About]:
    """Two noted fields in one row get their notes on opposite sides: on the same side,
    the far one's arrow would run through the near one."""
    areas = [n.area for n in notes if n.area and n.side in (Side.LEFT, Side.RIGHT)]
    return [replace(n, side=_free_side(n, areas)) for n in notes]


def _free_side(note: About, areas: Sequence[Rect]) -> Side:
    here = note.area
    if here is None or note.side not in (Side.LEFT, Side.RIGHT):
        return note.side
    row = [a for a in areas if a.y < here.bottom() and here.y < a.bottom()]
    blocked = {
        Side.LEFT: any(a.right() <= here.x for a in row),
        Side.RIGHT: any(a.x >= here.right() for a in row),
    }
    other = Side.RIGHT if note.side is Side.LEFT else Side.LEFT
    return other if blocked[note.side] and not blocked[other] else note.side


def grouped(notes: Sequence[About]) -> list[About]:
    """Neighbours with the same rules become one outline with one note."""
    out: list[About] = []
    for note in sorted(notes, key=_reading_order):
        last = out[-1] if out else None
        if last is not None and _alike(last, note):
            assert last.area is not None and note.area is not None
            names = (*last.text.names, *note.text.names)
            out[-1] = replace(
                last, text=replace(last.text, names=names), area=last.area.union(note.area)
            )
        else:
            out.append(note)
    return out


def _reading_order(note: About) -> tuple[str, float]:
    if note.area is None:
        return note.side.value, float("inf")
    x, y = note.area.center()
    return note.side.value, x if note.side in (Side.TOP, Side.BOTTOM) else y


def _alike(a: About, b: About) -> bool:
    if a.area is None or b.area is None or not a.text.before or not a.text.names:
        return False
    same = (a.side, a.text.before, a.text.lines, a.outline) == (
        b.side,
        b.text.before,
        b.text.lines,
        b.outline,
    )
    if a.side in (Side.TOP, Side.BOTTOM):
        in_line = abs(a.area.y - b.area.y) < _NEAR
        return same and in_line and b.area.x - a.area.right() < _NEAR
    in_line = abs(a.area.x - b.area.x) < _NEAR
    return same and in_line and b.area.y - a.area.bottom() < _NEAR


def dialog_around(shot_map: Sequence[Element], a: Rect) -> Rect | None:
    """The open pop-up `a` is on, if any."""
    dialog = next((e for e in shot_map if e.kind == Kind.DIALOG and e.name == "dialog"), None)
    if dialog is None:
        return None
    d = dialog.rect()
    return d if d.contains(a, 1.0) else None


def field_note(f: NewField) -> NoteText:
    """The team's short format: `[New] "Approver"`, its type, then one line per rule."""
    rules = [line.strip().removeprefix("- ") for line in (f.extra or "").split("\n")]
    copied = any(_COPIED.fullmatch(rule) for rule in rules)
    lines = [
        "" if copied else said_type(f.field_type),
        _flag("Required", f.required),
        _flag("Read only", f.readonly),
        _rule("Default =>", f.default),
        _rule("Invisible", f.invisible),
        _rule("Only", f.domain),
        _rule("Compute =>", f.compute),
        *rules,
    ]
    return NoteText((f'"{f.label}"',), _said(lines), "[New] ")


def button_note(b: NewButton) -> NoteText:
    """The same for a new button: no method names, they are for the developer's code."""
    seen_in = f"Visible only in {', '.join(b.states)}" if b.states and not b.invisible else ""
    lines = [seen_in, _rule("Invisible", b.invisible), _rule("On click:", b.action), *b.lines]
    kind = "Smart button" if b.smart else "Button"
    return NoteText((f'"{b.label}"',), _said(lines), f"[New] {kind} ")


def _said(lines: Sequence[str]) -> tuple[str, ...]:
    """Each rule once: a rule written out may repeat what its type or flag says."""
    clean = [line.strip().removeprefix("- ") for line in lines]
    return tuple(dict.fromkeys(line[:1].upper() + line[1:] for line in clean if line))


def _rule(word: str, value: str | None) -> str:
    said = (value or "").strip()
    if said.lower().startswith(f"{word.lower()} "):
        said = said[len(word) :].strip()
    return f"{word} {said}" if said else ""


def _flag(word: str, value: str | None) -> str:
    """ "Required", or "Required once submitted"."""
    if value is None or not value.strip():
        return ""
    return word if value.strip().lower() in _ALWAYS else f"{word} {value.strip()}"


def said_type(field_type: str) -> str:
    """ "many2one (res.users)" -> "Many2one to res.users", "Date" -> "Date"."""
    kind, inside = type_parts(field_type.partition(" on ")[0])
    if inside and (kind.endswith("2one") or kind.endswith("2many")):
        return f"{kind.capitalize()} to {inside.split()[0]}"
    if inside and kind == "selection":
        return f"Selection: {inside}"
    return kind.capitalize() or "Field"


def type_parts(field_type: str) -> tuple[str, str]:
    """A type as the plan writes it, in two: its kind, and what is in brackets (or after a
    space): "many2one (res.users)" -> ("many2one", "res.users")."""
    kind, _, rest = field_type.strip().replace("(", " ").replace(")", " ").partition(" ")
    return kind.lower(), " ".join(rest.split())
