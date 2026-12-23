"""Finding something on a screenshot by name, from the map recorded when it was taken.

An anchor is a field's technical name (`validity_date`), optionally with a kind
(`label:validity_date`, `field:`, `button:`, `column:`, `tab:`, `text:`, or `row:` for a
field together with its label), or the visible text (`Expiration`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import reduce

from odoo_ai.excalidraw import Rect

from .errors import ToolError
from .shots import Element, Kind


@dataclass(frozen=True, slots=True)
class AnyKind:
    """A bare name or visible text: the kinds of `NAME_ORDER` are tried, then texts."""

    name: str

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class OfKind:
    """`kind:name`, e.g. `button:action_confirm`, or `kind:text` for an element without
    a name."""

    kind: Kind
    name: str

    def __str__(self) -> str:
        return f"{self.kind.value}:{self.name}"


@dataclass(frozen=True, slots=True)
class Row:
    """`row:name`: a field together with its label."""

    name: str

    def __str__(self) -> str:
        return f"row:{self.name}"


Anchor = AnyKind | OfKind | Row

# Kinds tried, in order, for a bare name: what an annotation usually means.
NAME_ORDER = (
    Kind.FIELD,
    Kind.COLUMN,
    Kind.BUTTON,
    Kind.LABEL,
    Kind.TAB,
    Kind.STATUSBAR,
    Kind.STATUS,
    Kind.CELL,
    Kind.DIALOG,
)

_RANK = {
    Kind.DIALOG: 0,
    Kind.BUTTON: 1,
    Kind.STATUS: 1,
    Kind.FIELD: 2,
    Kind.LABEL: 2,
    Kind.CELL: 2,
    Kind.COLUMN: 3,
    Kind.TAB: 3,
    Kind.STATUSBAR: 3,
    Kind.ACTIVITY: 4,
    Kind.MESSAGE: 4,
    Kind.TEXT: 5,
    Kind.UNKNOWN: 5,
}


def parse_anchor(text: str) -> Anchor:
    text = text.strip()
    if ":" not in text:
        return AnyKind(text)
    prefix, name = text.split(":", 1)
    if prefix == "row":
        return Row(name.strip())
    kind = Kind.named(prefix)
    return OfKind(kind, name.strip()) if kind is not None else AnyKind(text)


def locate(elements: Sequence[Element], anchor: Anchor) -> Rect:
    """Where `anchor` is on the screenshot described by `elements`."""
    found = _find(elements, anchor)
    if found is None:
        found = _only_activity(elements, anchor)
    if found is None:
        raise ToolError(
            f'Nothing called "{anchor}" on this screenshot. Available: {_available(elements)}.'
        )
    return found


def _find(elements: Sequence[Element], anchor: Anchor) -> Rect | None:
    match anchor:
        case Row(wanted):
            parts = [
                e.rect()
                for e in (_by_name(elements, k, wanted) for k in (Kind.LABEL, Kind.FIELD))
                if e is not None
            ]
            return reduce(Rect.union, parts) if parts else None
        case OfKind(Kind.TEXT, wanted):
            return _by_text(elements, wanted, None)
        case OfKind(kind, wanted):
            e = _by_name(elements, kind, wanted)
            return e.rect() if e is not None else _by_text(elements, wanted, kind)
        case AnyKind(wanted):
            for kind in NAME_ORDER:
                e = _by_name(elements, kind, wanted)
                if e is not None:
                    return e.rect()
            return _by_text(elements, wanted, None)


def _by_name(elements: Sequence[Element], kind: Kind, wanted: str) -> Element | None:
    return next((e for e in elements if e.kind == kind and e.name and e.name == wanted), None)


def _only_activity(elements: Sequence[Element], anchor: Anchor) -> Rect | None:
    """An activity is made by the screen's own scenario, so its exact words vary; when it
    is the only one on the screen, it is the one meant."""
    if not (isinstance(anchor, OfKind) and anchor.kind == Kind.ACTIVITY):
        return None
    activities = [e for e in elements if e.kind == Kind.ACTIVITY]
    return activities[0].rect() if len(activities) == 1 else None


def _by_text(elements: Sequence[Element], wanted: str, kind: Kind | None) -> Rect | None:
    """The element showing `wanted`: an exact text before one that only contains it, and a
    real element (button, field, label...) before loose text such as a chatter line; among
    equals, the top-most one."""
    lower = wanted.lower()
    if not lower:
        return None
    candidates = [e for e in elements if kind is None or e.kind == kind]
    for exact in (True, False):
        matches = [
            e for e in candidates if (e.text.lower() == lower if exact else lower in e.text.lower())
        ]
        if matches:
            return min(matches, key=lambda e: (_RANK[e.kind], e.y, e.x)).rect()
    return None


def _available(elements: Sequence[Element]) -> str:
    """A short list of what can be pointed at, to help the assistant pick a valid anchor."""
    names = [e.anchor_text() for e in elements if e.kind not in (Kind.TEXT, Kind.UNKNOWN)]
    if not names:
        names = [f'"{e.text}"' for e in elements]
    names = [n for i, n in enumerate(names) if i == 0 or names[i - 1] != n]
    shown = names[:40]
    more = len(names) - len(shown)
    if more > 0:
        return f"{', '.join(shown)} and {more} more"
    if not shown:
        return "nothing (no map for this screenshot)"
    return ", ".join(shown)
