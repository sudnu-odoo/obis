"""What is done to a plan before its screenshots: fixes, the prototype it implies, and
what each screenshot must show."""

from collections.abc import Callable, Iterable, Iterator

from obis.mcp.anchors import AnyKind, OfKind, Row, name_of, parse_anchor
from obis.mcp.proto import (
    RELATIONS,
    ProtoButton,
    ProtoField,
    ProtoShow,
    Prototype,
    can_make,
    is_field_name,
)
from obis.mcp.proto_views import CURRENCY, status_field
from obis.mcp.scenario import Activity, Message, Scenario, Write, record_id
from obis.mcp.shots import Kind

from .names import use_prototype_names
from .notes import type_parts
from .schema import FieldPlace, NewButton, NewField, NoteSide, Screen, SpecPlan

TICKED_ROWS = 2
"""Rows ticked by themselves to show a list's bulk buttons."""

_FIELD_KINDS = (Kind.FIELD, Kind.LABEL)
_COLUMN_KINDS = (Kind.COLUMN, Kind.CELL)
_WORDS_FOR = ((">=", "at least"), ("<=", "at most"), (">", "above"), ("<", "below"))
_RULES = ("required", "default", "invisible", "readonly", "domain", "compute", "extra")


def wanted_fields(screen: Screen) -> list[str]:
    """The fields a screen's notes point at and its new fields: the screenshot opens the
    tab that holds them."""
    want: list[str] = []
    for name in [*_anchored_fields(screen), *(proto_name(f.technical) for f in screen.new_fields)]:
        if is_field_name(name) and name not in want:
            want.append(name)
    return want


def noted_names(screen: Screen) -> list[str]:
    """What the screen's notes are about, by name or text: its picture reaches to it."""
    new = [proto_name(f.technical) for f in screen.new_fields]
    opened = screen.scenario.dropdown if screen.scenario else None
    return [
        *new,
        *(name_of(n.anchor) for n in screen.notes if n.anchor),
        *([opened.field] if opened else []),
    ]


def shows_list(screen: Screen) -> bool:
    """Whether the page is a list of records, not one record, a setting or a report."""
    page = screen.page
    if page.startswith("model:"):
        return "/" not in page
    settings = "settings" in page or screen.model == "res.config.settings"
    other = settings or "/new" in page or page.startswith("/report/")
    return not other and record_id(page) is None


def example_values(screen: Screen) -> dict[str, str]:
    """What the screen's new fields show, by their name on the picture."""
    return {proto_name(f.technical): f.value for f in screen.new_fields if f.value}


def _anchored_fields(screen: Screen) -> Iterator[str]:
    for note in screen.notes:
        if note.anchor is None:
            continue
        match parse_anchor(note.anchor):
            case OfKind(kind=kind, name=name) if kind in (*_FIELD_KINDS, *_COLUMN_KINDS):
                yield name
            case Row(name=name) | AnyKind(name=name):
                yield name


def heal(plan: SpecPlan) -> None:
    """Fixes made here rather than sent back for a rebuild: the prototype completed, new
    models called by the name the database knows, what the layout cannot do dropped (a note
    side other than left or right, a new field's unknown place), and comparisons with a
    number said in words in the prose ("Total > 5,000" becomes "Total above 5,000")."""
    use_prototype_names(plan)
    if plan.prototype is not None:
        complete_prototype(plan.prototype)
    for screen in (sc for s in plan.sections for sc in s.screens):
        for note in screen.notes:
            if note.side == NoteSide.OTHER:
                note.side = None
        for f in screen.new_fields:
            if f.place == FieldPlace.OTHER:
                f.place = None
            if plan.prototype is not None and screen.model:
                _match_prototype(plan.prototype, screen.model, f)
    rewrite_prose(plan, operators_in_words)


def _match_prototype(proto: Prototype, model: str, f: NewField) -> None:
    """A field told on a screen and in the prototype under two names ("volume_before",
    "x_vol_before") is one field, known by its label: it keeps the prototype's name, which
    the example records use, and its target model when the screen leaves it out."""
    field_type, on_lines = _type_and_owner(f.field_type)
    own = [p for p in proto.fields if p.model == (on_lines or model)]
    named = next((p for p in own if p.name == proto_name(f.technical)), None)
    if named is None:
        label = f.label.strip().casefold()
        named = next((p for p in own if p.label.strip().casefold() == label), None)
        if named is None:
            return
        keep_x = f.technical.startswith("x_")
        f.technical = named.name if keep_x else named.name.removeprefix("x_")
    kind, inside = type_parts(field_type)
    if kind in RELATIONS and not inside and named.relation:
        real_names = {m.model: m.technical or m.model for m in proto.models}
        owner = f" on {on_lines}" if on_lines else ""
        f.field_type = f"{kind} ({real_names.get(named.relation, named.relation)}){owner}"


def complete_prototype(proto: Prototype) -> None:
    """What Odoo adds by itself, so asking for it fails: a new model's name field
    (x_name); and what Studio adds with the first amount: its currency."""
    new = [m.model for m in proto.models]
    for f in [f for f in proto.fields if f.name == "x_name" and f.model in new]:
        model = next(m for m in proto.models if m.model == f.model)
        model.name_label = model.name_label or f.label
        proto.fields.remove(f)
    _complete_lines(proto)
    for model in new:
        mine = [f for f in proto.fields if f.model == model]
        names = {f.name for f in mine}
        amounts = any(f.field_type == "monetary" for f in mine)
        if amounts and not names & {CURRENCY, "x_currency"}:
            proto.fields.append(
                ProtoField(
                    model=model,
                    name=CURRENCY,
                    label="Currency",
                    field_type="many2one",
                    relation="res.currency",
                )
            )


def _complete_lines(proto: Prototype) -> None:
    """Relations to a new model written by its real name, and the field by which lines
    point back to their document."""
    by_real_name = {m.technical: m.model for m in proto.models if m.technical}
    for f in proto.fields:
        f.relation = by_real_name.get(f.relation, f.relation)
    new = {m.model: m for m in proto.models}
    for f in [f for f in proto.fields if f.field_type == "one2many"]:
        if f.relation not in new:
            continue
        back = next(
            (
                b
                for b in proto.fields
                if (b.model, b.field_type, b.relation) == (f.relation, "many2one", f.model)
                and f.inverse in (None, b.name)
            ),
            None,
        )
        if back is None:
            back = ProtoField(
                model=f.relation,
                name=f.inverse or f"{proto_name(f.model)}_id",
                label=new[f.model].label if f.model in new else f.model.title().replace(".", " "),
                field_type="many2one",
                relation=f.model,
            )
            proto.fields.append(back)
        f.inverse = back.name


def new_model_names(proto: Prototype | None) -> set[str]:
    """The new models, by the prototype's name and by the real one."""
    models = proto.models if proto is not None else []
    return {name for m in models for name in (m.model, m.technical) if name}


def tabs_of_new_fields(plan: SpecPlan) -> dict[tuple[str, str], str]:
    """The tab of every new field that is in one, by (model, prototype name). A line's
    field is in the tab of its lines."""
    tabs: dict[tuple[str, str], str] = {}
    if plan.prototype is None:
        return tabs
    fields = plan.prototype.fields
    for f in fields:
        lines = f.field_type == "one2many"
        tab = f.tab or (f.label if lines else None)
        if tab is None:
            continue
        tabs[f.model, f.name] = tab
        if lines:
            for column in fields:
                if column.model == f.relation:
                    tabs.setdefault((f.model, column.name), tab)
    return tabs


def rewrite_prose(plan: SpecPlan, change: Callable[[str], str]) -> None:
    """Apply `change` to the plan's sentences for the reader. Names, anchors, pages,
    labels, example values and scenario contents are matched against Odoo and stay as
    written."""
    plan.title = change(plan.title)
    plan.need = change(plan.need)
    plan.context = [change(t) for t in plan.context]
    plan.tests = [change(t) for t in plan.tests]
    for step in plan.flow:
        step.lines = [change(t) for t in step.lines]
    for rule in plan.access:
        rule.can = [change(t) for t in rule.can]
        rule.cannot = [change(t) for t in rule.cannot]
    for f in plan.prototype.fields if plan.prototype else ():
        f.rules = [change(t) for t in f.rules]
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
    if plan.prototype is None:
        plan.prototype = Prototype()
    proto = plan.prototype
    _add_chatters(proto, screens)
    pop_ups = {sc.scenario.open_form for sc in screens if sc.scenario}
    for model in proto.models:
        if model.model in pop_ups and not (model.name_label or model.menu):
            model.leave_untitled()
    _add_shows(proto, (show for sc in screens if sc.model for show in _shown_columns(sc, sc.model)))
    for sc in screens:
        if sc.model and any(not b.smart for b in sc.new_buttons) and shows_list(sc):
            sc.scenario = sc.scenario or Scenario()
            sc.scenario.select = sc.scenario.select or TICKED_ROWS
        for b in sc.new_buttons:
            if sc.model:
                _add_button(proto, sc, sc.model, b)
    shown = {sc.model for sc in screens if sc.model}
    for sc in screens:
        for f in _implied_fields(proto, sc, sc.model) if sc.model else ():
            known = _declared(proto, f, sc, shown)
            if known is None:
                proto.fields.append(f)
            else:
                _also_place(known, f)
    complete_prototype(proto)


def _add_chatters(proto: Prototype, screens: Iterable[Screen]) -> None:
    """A new model gets a chatter when a scenario writes in it."""
    writing = {
        sc.model or sc.page.removeprefix("model:").split("/")[0]
        for sc in screens
        for step in (sc.scenario.steps if sc.scenario else ())
        if isinstance(step.root, Activity | Message)
    }
    for model in proto.models:
        model.chatter = model.chatter or model.model in writing


def _add_shows(proto: Prototype, shows: Iterable[ProtoShow]) -> None:
    for c in shows:
        if not any(p.model == c.model and p.field == c.field for p in proto.shows):
            proto.shows.append(c)


def _add_button(proto: Prototype, screen: Screen, model: str, b: NewButton) -> None:
    """The button once per form, seen in the statuses any screen gives it, and always on
    the screen that tells about it."""
    states = list(b.states)
    status = status_shown(proto, screen)
    if states and status is not None and status not in states:
        states.append(status)
    bulk = shows_list(screen) and not b.smart
    known = next(
        (p for p in proto.buttons if (p.label, p.model, p.bulk) == (b.label, model, bulk)), None
    )
    if known is None:
        proto.buttons.append(
            ProtoButton(
                model=model,
                label=b.label,
                after=b.after,
                smart=b.smart,
                value=b.value,
                states=[] if bulk else states,
                bulk=bulk,
            )
        )
    elif known.states and states:
        known.states += [s for s in states if s not in known.states]
    else:
        known.states = known.states or states


def status_shown(proto: Prototype, screen: Screen) -> str | None:
    """The status of the example record a screen shows ("model:x_contract/2"), after its
    scenario."""
    model, _, place = screen.page.removeprefix("model:").partition("/")
    owner = next((m for m in proto.models if m.model == model), None)
    status = status_field(proto, model)
    if owner is None or status is None or not place.isdecimal():
        return None
    for step in reversed(screen.scenario.steps if screen.scenario else []):
        if isinstance(step.root, Write) and isinstance(step.root.values.get(status.name), str):
            return str(step.root.values[status.name])
    index = int(place) - 1
    value = owner.samples[index].get(status.name) if 0 <= index < len(owner.samples) else None
    return value if isinstance(value, str) else None


def _declared(
    proto: Prototype, f: ProtoField, screen: Screen, shown: set[str]
) -> ProtoField | None:
    """The field when the prototype has it already: on its model or on that model's lines.
    On an existing model, another existing one may hold it (a line's field told on its
    order), or the pop-up open over the screen. Never a model that only has a field of the
    same name: "Loan" on a return's lines is not "Loan" on the invoice, and the "Code" of
    a company is not the one of a project, `shown` on a screen of its own."""
    new = {m.model for m in proto.models}
    named = [p for p in proto.fields if p.name == f.name]
    if f.model not in new:
        pop_up = screen.scenario.open_form if screen.scenario else None
        elsewhere = new | shown
        own = [p for p in named if p.model == f.model]
        others = [p for p in named if p.model == pop_up or p.model not in elsewhere]
        return next(iter([*own, *others]), None)
    lines = {p.relation for p in proto.fields if p.model == f.model and p.field_type == "one2many"}
    return next((p for p in named if p.model == f.model or p.model in lines), None)


def _also_place(known: ProtoField, asked: ProtoField) -> None:
    """A field told on its form and on its list is placed on both, wherever it was
    declared first."""
    if known.model != asked.model:
        return
    known.list_after = known.list_after or asked.list_after
    if not (known.after or known.tab):
        known.after, known.tab = asked.after, asked.tab


def _implied_fields(proto: Prototype, screen: Screen, model: str) -> Iterator[ProtoField]:
    for f in screen.new_fields:
        field_type, owner = _type_and_owner(f.field_type)
        kind, inside = type_parts(field_type)
        relation = inside.split()[0] if inside and kind in RELATIONS else None
        if not can_make(kind) or (kind in RELATIONS and relation is None):
            continue
        if kind == "one2many" and relation not in new_model_names(proto):
            continue
        lines = (owner is not None and owner != model) or shows_list(screen)
        choices = [c.strip() for c in inside.split(",") if c.strip()]
        yield ProtoField(
            model=owner or model,
            name=proto_name(f.technical),
            label=f.label,
            selection=(choices or [f.value or "Value"]) if kind == "selection" else [],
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
    when a note or a link points into it, by its kind or by its words. Elsewhere it is
    hidden, so the form takes the whole width and notes sit next to what they point at
    instead of their arrows crossing the chatter."""
    posted = _posted(screen)
    if any(
        n.anchor is not None and (_into_chatter(n.anchor) or _tells(posted, n.anchor))
        for n in screen.notes
    ):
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


def _posted(screen: Screen) -> list[str]:
    """What the screen's scenario writes in the chatter."""
    steps = [step.root for step in screen.scenario.steps] if screen.scenario else []
    messages = [step.body for step in steps if isinstance(step, Message)]
    return messages + [step.summary for step in steps if isinstance(step, Activity)]


def _tells(posted: list[str], anchor: str) -> bool:
    wanted = " ".join(name_of(anchor).lower().split())
    return bool(wanted) and any(wanted in " ".join(text.lower().split()) for text in posted)
