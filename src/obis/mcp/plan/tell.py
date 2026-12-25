"""The notes a prototype gives by itself: every field of a new model is told once, with its
type and rules, on the first picture of its form or of its tab. So the assistant describes
a field in one place only, and no field is left out of the drawing."""

import re
from collections.abc import Iterator

from obis.mcp.anchors import AnyKind, OfKind, Row, parse_anchor
from obis.mcp.proto import ProtoField, ProtoModel, Prototype
from obis.mcp.proto_views import CURRENCY

from .prepare import proto_name
from .schema import NewField, Screen, Section, SpecPlan


def tell_new_models(plan: SpecPlan) -> None:
    """Add to each new model's form its fields, and after it a picture of each tab that has
    something to tell and is not in the plan yet."""
    if plan.prototype is None:
        return
    lines_told: set[str] = set()
    for model in plan.prototype.models:
        place = _form_of(plan, model.model)
        if place is None:
            continue
        section, form = place
        told = _Told(plan, model.model)
        proto = _Teller(plan.prototype, model)
        form.new_fields += told.rest(proto.header(), [form])
        if form.tab is not None or _is_wizard(form, model.model):
            continue
        at = section.screens.index(form) + 1
        for tab in proto.tabs():
            own = _tab_screen(plan, model.model, tab)
            pictures = [form, own] if own is not None else [form]
            fields = told.rest(proto.on_tab(tab, lines_told), pictures)
            if own is not None:
                own.new_fields += fields
            elif fields:
                section.screens.insert(at, _picture_of_tab(form, tab, fields))
                at += 1


def _form_of(plan: SpecPlan, model: str) -> tuple[Section, Screen] | None:
    """The first picture of the model's whole form, or of it as a pop-up."""
    every = [(s, sc) for s in plan.sections for sc in s.screens]
    return next(
        (
            (s, sc)
            for s, sc in every
            if _is_wizard(sc, model) or (sc.tab is None and _shows_form(sc, model))
        ),
        None,
    )


def _shows_form(screen: Screen, model: str) -> bool:
    return screen.page.startswith(f"model:{model}/")


def _is_wizard(screen: Screen, model: str) -> bool:
    return screen.scenario is not None and screen.scenario.open_form == model


def _tab_screen(plan: SpecPlan, model: str, tab: str) -> Screen | None:
    return next(
        (
            sc
            for s in plan.sections
            for sc in s.screens
            if _shows_form(sc, model) and sc.tab and sc.tab.casefold() == tab.casefold()
        ),
        None,
    )


def _picture_of_tab(form: Screen, tab: str, fields: list[NewField]) -> Screen:
    name = re.sub(r"\W+", "_", tab.lower()).strip("_")
    return Screen(
        name=f"{form.name}_{name}", page=form.page, model=form.model, tab=tab, new_fields=fields
    )


class _Told:
    """What the plan already tells about a new model, so it is not told twice."""

    def __init__(self, plan: SpecPlan, model: str) -> None:
        self._screens = [
            sc
            for s in plan.sections
            for sc in s.screens
            if sc.model == model or _shows_form(sc, model) or _is_wizard(sc, model)
        ]
        self._names = {proto_name(f.technical) for sc in self._screens for f in sc.new_fields}

    def rest(self, fields: Iterator[NewField], pictures: list[Screen]) -> list[NewField]:
        """The fields not told yet, for these pictures."""
        rest = []
        for f in fields:
            if f.technical in self._names:
                continue
            f.extra = "\n".join([*(f.extra or "").split("\n"), *_notes_on(f.technical, pictures)])
            rest.append(f)
        return rest


def _notes_on(name: str, pictures: list[Screen]) -> list[str]:
    """What a note on these pictures already says about the field: it moves into the
    field's own note. A note on a list or on another case stays where it was put."""
    lines: list[str] = []
    for screen in pictures:
        for note in [n for n in screen.notes if n.anchor and _names_field(n.anchor, name)]:
            lines += note.lines
            screen.notes.remove(note)
    return lines


def _names_field(anchor: str, name: str) -> bool:
    match parse_anchor(anchor):
        case Row(name=named) | OfKind(name=named) | AnyKind(name=named):
            return named == name
    return False


class _Teller:
    """A new model's fields as notes."""

    def __init__(self, proto: Prototype, model: ProtoModel) -> None:
        self._proto = proto
        self._model = model
        self._real_names = {m.model: m.technical or m.model for m in proto.models}

    def header(self) -> Iterator[NewField]:
        name = ProtoField(
            model=self._model.model,
            name="x_name",
            label=self._model.name_label or "Name",
            field_type="char",
            rules=self._model.name_rules,
        )
        if not self._model.untitled:
            yield self._note(name)
        for f in self._own():
            if _tab_of(f) is None:
                yield self._note(f)

    def tabs(self) -> list[str]:
        return list(dict.fromkeys(tab for f in self._own() if (tab := _tab_of(f))))

    def on_tab(self, tab: str, lines_told: set[str]) -> Iterator[NewField]:
        """The tab's fields; lines are told as columns, the first time they are shown.
        Records people also open from a menu are told on their own form."""
        for f in self._own():
            if _tab_of(f) != tab:
                continue
            yield self._note(f)
            lines = next((m for m in self._proto.models if m.model == f.relation), None)
            if lines is None or lines.menu or lines.model in lines_told:
                continue
            lines_told.add(lines.model)
            teller = _Teller(self._proto, lines)
            for column in teller.header():
                if column.technical != f.inverse:
                    column.field_type += f" on {lines.model}"
                    yield column

    def _own(self) -> Iterator[ProtoField]:
        return (
            f for f in self._proto.fields if f.model == self._model.model and f.name != CURRENCY
        )

    def _note(self, f: ProtoField) -> NewField:
        relation = self._real_names.get(f.relation or "", f.relation or "")
        inside = ", ".join(f.selection) or relation
        return NewField(
            label=f.label,
            technical=f.name,
            field_type=f"{f.field_type} ({inside})" if inside else f.field_type,
            extra="\n".join(f.rules),
            tab=_tab_of(f),
        ).as_derived()


def _tab_of(f: ProtoField) -> str | None:
    return f.tab or (f.label if f.field_type == "one2many" else None)
