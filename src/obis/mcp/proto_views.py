"""The screens of a prototype's new models, as Odoo view XML: a form laid out like Odoo's
own (header, title, two columns, tabs, lines in a table) and a list."""

import itertools
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from xml.sax.saxutils import quoteattr

if TYPE_CHECKING:
    from .proto import ProtoButton, ProtoField, ProtoModel, Prototype

MAX_COLUMNS = 14
"""Columns shown in the list of a model people open from a menu, on a window made wide
enough for their titles. The others are optional, as in Odoo. Lines show all of theirs."""

COLUMN_WIDTH = 150
"""About what a column with its title takes, in pixels."""

ONE_COLUMN = 4
"""Up to this many fields stay in one column."""

NOT_IN_LISTS = ("one2many", "many2many", "text", "html", "signature")
WIDGETS = {"many2many": "many2many_tags", "signature": "signature"}
CURRENCY = "x_currency_id"
CHATTER = "<chatter/>"
"""Written as today's Odoo does; the setup script knows the older way."""
STATUS_NAMES = ("x_state", "x_status")
"""A selection with one of these names is the form's status bar."""


@dataclass(frozen=True, slots=True)
class ModelViews:
    """A new model's screens. A button's `name` is `button_name` of its place in the
    prototype: its action only gets an id once created."""

    form: str
    list: str


def button_name(index: int) -> str:
    return f"proto_button_{index}"


def choice_value(label: str) -> str:
    """The stored value of a selection's choice."""
    return re.sub(r"[^A-Za-z0-9_]+", "_", label.lower())


def status_field(p: "Prototype", model: str) -> "ProtoField | None":
    """The selection shown as the form's status bar."""
    return next(
        (
            f
            for f in p.fields
            if f.model == model and f.field_type == "selection" and _is_status(f.name)
        ),
        None,
    )


def _is_status(name: str) -> bool:
    return name in STATUS_NAMES


def model_views(p: "Prototype", model: "ProtoModel") -> ModelViews:
    return ModelViews(form=_form(p, model), list=_list(p, model))


def list_width(p: "Prototype", model: str) -> int:
    """The width the new model's list needs to show its columns' titles in full."""
    return COLUMN_WIDTH * (min(sum(1 for _ in _columns(p, model)), MAX_COLUMNS) + 1)


def form_field(p: "Prototype", f: "ProtoField") -> str:
    """A new field on a form: lines as a table of their own model's columns, tags for a
    many2many."""
    if f.field_type == "one2many":
        columns = "".join(_columns(p, f.relation or "", without=f.inverse))
        return f'<field name="{f.name}"><list>{columns}</list></field>'
    kind = WIDGETS.get(f.field_type)
    widget = f' widget="{kind}"' if kind else ""
    hidden = ' invisible="1"' if f.name == CURRENCY else ""
    return f'<field name="{f.name}"{widget}{hidden}/>'


def tab_content(p: "Prototype", fields: Sequence["ProtoField"]) -> str:
    """A tab's fields in their order: single fields in columns, lines over the whole
    width."""
    runs = itertools.groupby(fields, key=lambda f: f.field_type == "one2many")
    return "".join(
        "".join(form_field(p, f) for f in own) if lines else _group(p, own)
        for lines, own in ((lines, list(run)) for lines, run in runs)
    )


def _group(p: "Prototype", fields: Sequence["ProtoField"]) -> str:
    shown = [f for f in fields if f.name != CURRENCY]
    middle = len(shown) if len(shown) <= ONE_COLUMN else (len(shown) + 1) // 2
    hidden = [f for f in fields if f.name == CURRENCY]
    left, right = [*shown[:middle], *hidden], shown[middle:]
    columns = "".join(
        f"<group>{''.join(form_field(p, f) for f in column)}</group>" for column in (left, right)
    )
    return f"<group>{columns}</group>"


def _form(p: "Prototype", model: "ProtoModel") -> str:
    status = status_field(p, model.model)
    fields = [f for f in p.fields if f.model == model.model and f is not status]
    header, box = _buttons(p, model.model, status)
    if status is not None:
        header += f'<field name="{status.name}" widget="statusbar"/>'
    tabs: dict[str, list[ProtoField]] = {}
    for f in fields:
        # Lines asked for outside a tab still get one, as on Odoo's own documents.
        tab = f.tab or (f.label if f.field_type == "one2many" else None)
        if tab is not None:
            tabs.setdefault(tab, []).append(f)
    in_tabs = {id(f) for own in tabs.values() for f in own}
    pages = "".join(
        f'<page string={quoteattr(tab)} name="tab_{i}">{tab_content(p, own)}</page>'
        for i, (tab, own) in enumerate(tabs.items())
    )
    return (
        "<form>"
        + (f"<header>{header}</header>" if header else "")
        + "<sheet>"
        + (f'<div class="oe_button_box" name="button_box">{box}</div>' if box else "")
        + ("" if model.untitled else _title(model))
        + _group(p, [f for f in fields if id(f) not in in_tabs])
        + (f"<notebook>{pages}</notebook>" if pages else "")
        + "</sheet>"
        + (CHATTER if model.chatter else "")
        + "</form>"
    )


def _title(model: "ProtoModel") -> str:
    name = f'<field name="x_name"{_name_label(model)}{_name_hint(model)}/>'
    return f'<div class="oe_title"><h1>{name}</h1></div>'


def _list(p: "Prototype", model: "ProtoModel") -> str:
    bulk = "".join(
        f'<button name="{button_name(i)}" type="action" string={quoteattr(b.label)}/>'
        for i, b in enumerate(p.buttons)
        if b.model == model.model and b.bulk
    )
    header = f"<header>{bulk}</header>" if bulk else ""
    return f"<list>{header}{''.join(_columns(p, model.model))}</list>"


def _columns(p: "Prototype", model: str, without: str | None = None) -> Iterator[str]:
    """The model's list columns: its name, then its fields that are not in a tab."""
    owner = next((m for m in p.models if m.model == model), None)
    yield f'<field name="x_name"{_name_label(owner) if owner else ""}/>'
    asked = {s.field for s in p.shows}
    limit = MAX_COLUMNS if owner is not None and owner.menu else None
    shown = 1
    for f in p.fields:
        if f.model != model or f.name == without or f.tab or f.field_type in NOT_IN_LISTS:
            continue
        if f.name == CURRENCY:
            yield f'<field name="{f.name}" column_invisible="1"/>'
            continue
        shown += 1
        fits = limit is None or shown <= limit or f.name in asked
        yield f'<field name="{f.name}" optional="{"show" if fits else "hide"}"/>'


def _name_label(model: "ProtoModel") -> str:
    return f" string={quoteattr(model.name_label)}" if model.name_label else ""


def _name_hint(model: "ProtoModel") -> str:
    """The name is a title without a label: an empty one still says what it is."""
    return f" placeholder={quoteattr(model.name_label)}" if model.name_label else ""


def _buttons(p: "Prototype", model: str, status: "ProtoField | None") -> tuple[str, str]:
    """The model's header buttons and its smart buttons."""
    header, box = "", ""
    mains = _main_buttons([b for b in p.buttons if b.model == model and not (b.smart or b.bulk)])
    own = [(i, b) for i, b in enumerate(p.buttons) if b.model == model and not b.bulk]
    for i, b in sorted(own, key=lambda placed: id(placed[1]) not in mains):
        only_in = _hidden_unless(b, status)
        if b.smart:
            box += (
                f'<button name="{button_name(i)}" type="action" class="oe_stat_button" '
                f'icon="fa-files-o"{only_in}><div class="o_stat_info">'
                f'<span class="o_stat_value">{_text(b.value or "")}</span>'
                f'<span class="o_stat_text">{_text(b.label)}</span></div></button>'
            )
            continue
        main = ' class="btn-primary"' if id(b) in mains else ""
        header += (
            f'<button name="{button_name(i)}" type="action" '
            f"string={quoteattr(b.label)}{main}{only_in}/>"
        )
    return header, box


def _main_buttons(buttons: Sequence["ProtoButton"]) -> set[int]:
    """The `id` of the buttons shown as the main one, at most one per status: the button of
    few statuses (Submit, in Draft) before the one of many (Cancel)."""
    mains: set[int] = set()
    taken: set[str] = set()
    always_seen = len({s for b in buttons for s in b.states}) + 1
    for b in sorted(buttons, key=lambda b: len(b.states) or always_seen):
        if taken.isdisjoint(b.states) and (b.states or not mains):
            mains.add(id(b))
            taken.update(b.states)
    return mains


def _hidden_unless(b: "ProtoButton", status: "ProtoField | None") -> str:
    if status is None or not b.states:
        return ""
    values = ", ".join(f"'{choice_value(s)}'" for s in b.states)
    return f' invisible="{status.name} not in ({values},)"'


def _text(value: str) -> str:
    return quoteattr(value)[1:-1]
