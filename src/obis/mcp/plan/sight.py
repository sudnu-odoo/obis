"""Whether a new field is on its picture, and a better place for one that is not: next to a
field the page does show, rather than a build that stops."""

from collections.abc import Iterator, Mapping, Sequence

from obis.mcp import anchors
from obis.mcp.anchors import Anchor, Found, OfKind, Row
from obis.mcp.errors import ToolError
from obis.mcp.proto import ProtoField
from obis.mcp.proto_views import STATUS_NAMES
from obis.mcp.shots import Element, Kind

from .prepare import proto_name, tabs_of_new_fields
from .schema import NewField, Screen, ShotData, SpecPlan


def find(shot_map: Sequence[Element], anchor: Anchor) -> Found | None:
    try:
        return anchors.find(shot_map, anchor)
    except ToolError:
        return None


def find_new_field(shot_map: Sequence[Element], f: NewField) -> Found | None:
    """Where a new field really is on a picture."""
    places = (find(shot_map, wanted) for wanted in _places(f))
    return next((found for found in places if found is not None), None)


def _places(f: NewField) -> Iterator[Anchor]:
    names = (f.technical, proto_name(f.technical))
    on_lines = " on " in f.field_type
    if names[1] in STATUS_NAMES and not on_lines:
        yield OfKind(Kind.STATUSBAR, "statusbar")
    if not on_lines:
        yield from (Row(n) for n in names)
    yield from (OfKind(Kind.COLUMN, n) for n in names)


def place_in_sight(plan: SpecPlan, shots: Mapping[str, ShotData]) -> list[str]:
    """Move each new field that its picture does not show (its neighbour is hidden there)
    next to one the picture does show; what was moved, for the assistant."""
    if plan.prototype is None:
        return []
    tabs = tabs_of_new_fields(plan)
    new_models = {m.model for m in plan.prototype.models}
    moved = []
    for screen in (sc for s in plan.sections for sc in s.screens):
        shot = shots.get(screen.name)
        if shot is None or screen.model in new_models:
            continue
        for f in screen.new_fields:
            name = proto_name(f.technical)
            if (screen.model or "", name) in tabs or find_new_field(shot.map, f) is not None:
                continue
            known = _made(plan.prototype.fields, screen, f)
            neighbour = _move(known, shot.map) if known is not None else None
            if neighbour is not None:
                moved.append(
                    f'{screen.name}: "{f.near}" is not seen on that page, so "{f.label}" was put '
                    f"after {neighbour} (another `near` places it elsewhere)."
                )
    return moved


def _made(fields: Sequence[ProtoField], screen: Screen, f: NewField) -> ProtoField | None:
    owner = f.field_type.partition(" on ")[2].strip() or screen.model
    name = proto_name(f.technical)
    return next((p for p in fields if (p.model, p.name) == (owner, name)), None)


def _move(known: ProtoField, shot_map: Sequence[Element]) -> str | None:
    """Put the field after one the picture shows; the name of that one."""
    if known.list_after is not None:
        titles = [e.name for e in shot_map if e.kind is Kind.COLUMN and e.text and _exists(e)]
        if titles:
            # The first column is the record's own name or number.
            known.list_after = titles[min(1, len(titles) - 1)]
            return known.list_after
    if known.after is None:
        return None
    columns = {e.name for e in shot_map if e.kind in (Kind.CELL, Kind.COLUMN)}
    labels = {e.name for e in shot_map if e.kind is Kind.LABEL} - columns
    shown = [e.name for e in shot_map if e.kind is Kind.FIELD and e.name in labels and _exists(e)]
    if not shown:
        return None
    known.after = shown[0]
    return known.after


def _exists(e: Element) -> bool:
    """Whether it is a field Odoo has already, not one of the prototype's."""
    return bool(e.name) and not e.name.startswith("x_")
