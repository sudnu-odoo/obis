"""What is done to a plan before its screenshots: fixes, the prototype it implies, and
what each screenshot must show."""

import re
from collections.abc import Callable, Iterator

from odoo_ai.mcp.anchors import AnyKind, OfKind, Row, parse_anchor
from odoo_ai.mcp.proto import (
    ProtoButton,
    ProtoField,
    ProtoShow,
    Prototype,
    can_make,
    is_field_name,
)
from odoo_ai.mcp.shots import Kind

from .schema import FieldPlace, NewButton, NewField, NoteSide, Screen, SpecPlan

_FIELD_KINDS = (Kind.FIELD, Kind.LABEL)
_COLUMN_KINDS = (Kind.COLUMN, Kind.CELL)
_WORDS_FOR = ((">=", "at least"), ("<=", "at most"), (">", "above"), ("<", "below"))
_RULES = ("required", "default", "invisible", "readonly", "domain", "compute", "extra")


def wanted_fields(screen: Screen) -> list[str]:
    """The fields a screen's notes point at and its new fields: the screenshot opens the
    tab that holds them."""
    want: list[str] = []
    for name in [*_anchored_fields(screen), *(f.technical for f in screen.new_fields)]:
        if is_field_name(name) and name not in want:
            want.append(name)
    return want


def _anchored_fields(screen: Screen) -> Iterator[str]:
    for note in screen.notes:
        if note.anchor is None:
            continue
        match parse_anchor(note.anchor):
            case OfKind(kind=kind, name=name) if kind in _FIELD_KINDS:
                yield name
            case Row(name=name) | AnyKind(name=name):
                yield name


def heal(plan: SpecPlan) -> None:
    """Fixes made here rather than sent back for a rebuild: the prototype completed,
    what the layout cannot do dropped (a note side other than left or right, a new
    field's unknown place), and comparisons with a number said in words in the prose
    ("Total > 5,000" becomes "Total above 5,000")."""
    if plan.prototype is not None:
        complete_prototype(plan.prototype)
    for screen in (sc for s in plan.sections for sc in s.screens):
        for note in screen.notes:
            if note.side == NoteSide.OTHER:
                note.side = None
        for f in screen.new_fields:
            if f.place == FieldPlace.OTHER:
                f.place = None
    rewrite_prose(plan, operators_in_words)


def complete_prototype(proto: Prototype) -> None:
    """What Odoo adds by itself, so asking for it fails: a new model's name field
    (x_name); and what Studio adds with the first amount: its currency."""
    new = [m.model for m in proto.models]
    proto.fields = [f for f in proto.fields if not (f.name == "x_name" and f.model in new)]
    for model in new:
        mine = [f for f in proto.fields if f.model == model]
        names = {f.name for f in mine}
        amounts = any(f.field_type == "monetary" for f in mine)
        if amounts and not names & {"x_currency_id", "x_currency"}:
            proto.fields.append(
                ProtoField(
                    model=model,
                    name="x_currency_id",
                    label="Currency",
                    field_type="many2one",
                    relation="res.currency",
                )
            )


def rewrite_prose(plan: SpecPlan, change: Callable[[str], str]) -> None:
    """Apply `change` to the plan's sentences for the reader. Names, anchors, pages,
    labels, example values and scenario contents are matched against Odoo and stay as
    written."""
    plan.title = change(plan.title)
    plan.need = change(plan.need)
    plan.context = [change(t) for t in plan.context]
    plan.tests = [change(t) for t in plan.tests]
    for link in plan.links:
        link.label = _maybe(change, link.label)
    for section in plan.sections:
        section.title = change(section.title)
        section.text = [change(t) for t in section.text]
        section.note = _maybe(change, section.note)
        for screen in section.screens:
            _rewrite_screen(screen, change)


def _rewrite_screen(screen: Screen, change: Callable[[str], str]) -> None:
    screen.condition = _maybe(change, screen.condition)
    screen.caption = _maybe(change, screen.caption)
    for note in screen.notes:
        note.lines = [change(t) for t in note.lines]
    for f in screen.new_fields:
        for rule in _RULES:
            setattr(f, rule, _maybe(change, getattr(f, rule)))
    for b in screen.new_buttons:
        b.invisible = _maybe(change, b.invisible)
        b.action = _maybe(change, b.action)
        b.lines = [change(t) for t in b.lines]


def _maybe(change: Callable[[str], str], text: str | None) -> str | None:
    return None if text is None else change(text)


def field_rules(f: NewField) -> list[str]:
    """A new field's rules that are set, in order."""
    return [v for v in (getattr(f, rule) for rule in _RULES) if v is not None]


def button_lines(b: NewButton) -> list[str]:
    """A new button's wording: when hidden, what a click does, then its other lines."""
    return [t for t in (b.invisible, b.action) if t is not None] + b.lines


def operators_in_words(text: str) -> str:
    """ " > 5,000" becomes " above 5,000" (and >=, <=, < alike); a comparison of two
    names stays, for the wording check to flag."""
    out = text
    for op, word in _WORDS_FOR:
        pattern = f" {op} "
        start = 0
        while (at := out.find(pattern, start)) >= 0:
            rest = out[at + len(pattern) :]
            if rest[:1] and (rest[0] in "0123456789$€£¥"):
                out = f"{out[:at]} {word} {rest}"
                start = at + len(word) + 2
            else:
                start = at + len(pattern)
    return out


def auto_prototype(plan: SpecPlan) -> None:
    """New fields the plan lists on a screen but did not prototype are prototyped all
    the same, so they are really on the screenshot (never text written over it). Only
    for a screen whose model is known, and types that can be made as data."""
    screens = [sc for s in plan.sections for sc in s.screens]
    added = [f for sc in screens if sc.model for f in _implied_fields(sc, sc.model)]
    buttons = [
        ProtoButton(model=sc.model, label=b.label, after=b.after, smart=b.smart, value=b.value)
        for sc in screens
        if sc.model
        for b in sc.new_buttons
    ]
    shows = [
        show
        for sc in screens
        if not sc.page.startswith("model:") and sc.model
        for show in _shown_columns(sc, sc.model)
    ]
    if plan.prototype is None:
        plan.prototype = Prototype()
    proto = plan.prototype
    for c in shows:
        if not any(p.model == c.model and p.field == c.field for p in proto.shows):
            proto.shows.append(c)
    for b in buttons:
        if not any(p.label == b.label and p.model == b.model for p in proto.buttons):
            proto.buttons.append(b)
    for f in added:
        if not any(p.name == f.name for p in proto.fields):
            proto.fields.append(f)


def _implied_fields(screen: Screen, model: str) -> Iterator[ProtoField]:
    for f in screen.new_fields:
        field_type, owner = _type_and_owner(f.field_type)
        words = [w for w in re.split(r"[ ()]", field_type) if w]
        kind = words[0].lower() if words else ""
        relation = words[1] if len(words) > 1 and kind.startswith("many2") else None
        if not can_make(kind) or (kind.startswith("many2") and relation is None):
            continue
        lines = owner is not None and owner != model
        yield ProtoField(
            model=owner or model,
            name=proto_name(f.technical),
            label=f.label,
            selection=[f.value or "Value"] if kind == "selection" else [],
            field_type=kind,
            relation=relation,
            after=f.near if not lines and f.tab is None and f.near else None,
            list_after=f.near if lines and f.near else None,
            tab=f.tab,
        )


def _type_and_owner(field_type: str) -> tuple[str, str | None]:
    """ "float on stock.move": a field of the screen's lines, not of the screen."""
    kind, sep, owner = field_type.partition(" on ")
    if sep and owner.strip():
        return kind, owner.strip()
    return field_type, None


def _shown_columns(screen: Screen, model: str) -> Iterator[ProtoShow]:
    """A column a note points at may be hidden by default (optional): show it, so the
    note lands on it without the AI having to know."""
    for note in screen.notes:
        if note.anchor is None:
            continue
        match parse_anchor(note.anchor):
            case OfKind(kind=kind, name=name) if kind in _COLUMN_KINDS and is_field_name(name):
                yield ProtoShow(model=model, field=name)


def proto_name(technical: str) -> str:
    """The prototype's name for a new field: Studio-like data fields start with x_."""
    clean = "".join(
        c if (c.isascii() and c.isalnum()) or c == "_" else "_" for c in technical.lower()
    )
    return clean if clean.startswith("x_") else f"x_{clean}"


def needs_chatter(plan: SpecPlan, screen: Screen) -> bool:
    """Whether a screen's screenshot must show the chatter (activities, messages): only
    when a note or a link points into it. Elsewhere it is hidden, so the form takes the
    whole width and notes sit next to what they point at instead of their arrows
    crossing the chatter."""
    if any(n.anchor is not None and _into_chatter(n.anchor) for n in screen.notes):
        return True
    return any(
        (
            link.from_ == screen.name
            and link.from_anchor is not None
            and _into_chatter(link.from_anchor)
        )
        or (link.to == screen.name and link.to_anchor is not None and _into_chatter(link.to_anchor))
        for link in plan.links
    )


def _into_chatter(anchor: str) -> bool:
    a = anchor.strip().lower()
    return a.startswith(("activity:", "message:")) or "chatter" in a
