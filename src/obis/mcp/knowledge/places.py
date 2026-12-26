"""Where forms show a field or a button: its tab and section, when it is hidden or locked,
and who sees it."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field

_DEEPEST = 8
_NOT_FORMS = frozenset({"list", "tree", "kanban", "search", "pivot", "graph", "calendar", "gantt"})
_NOT_FORMS_EITHER = frozenset({"activity", "cohort", "map", "grid", "hierarchy", "qweb"})


@dataclass(frozen=True, slots=True)
class Place:
    path: str
    rules: str


@dataclass(slots=True)
class PlaceReader:
    """Reads forms one by one; a part that one module adds to another's form gets its whole
    place only at the end."""

    _places: dict[str, list[Place]] = field(default_factory=dict)
    _parts: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Each named part of a form: where it is, and what it is in."""

    def read(self, model: str, arch: ET.Element) -> None:
        for node in arch:
            if node.tag not in _NOT_FORMS | _NOT_FORMS_EITHER:
                self._read(model, node, "")

    def place(self, name: str) -> Place | None:
        """The first form place of `model.field` that says most: hidden copies, there only
        for other fields to use, do not count."""
        whole = [Place(self._whole(one.path), one.rules) for one in self._places.get(name, [])]
        return max(whole, key=lambda one: bool(one.path), default=None)

    def _read(self, model: str, node: ET.Element, inside: str) -> None:
        if not isinstance(node.tag, str):
            return
        around = inside
        extends = node.tag == "xpath" or node.get("position") is not None
        if extends:
            beside = node.get("position") in ("after", "before", "replace")
            target = _target(node)
            inside = f"@{'^' if beside else ''}{model}.{target}" if target else ""
        elif node.tag in ("page", "group") and node.get("string"):
            inside = " > ".join(part for part in (inside, node.get("string")) if part)
        if not extends and (name := node.get("name")):
            self._parts.setdefault(f"{model}.{name}", (inside, around))
            if node.tag in ("field", "button", "page") and not _never_shown(node):
                kept = Place(around, "; ".join(_rules(node)))
                self._places.setdefault(f"{model}.{name}", []).append(kept)
        if node.tag == "field" and not extends:
            return  # A list inside a form shows another model.
        for child in node:
            self._read(model, child, inside)

    def _whole(self, path: str) -> str:
        for _ in range(_DEEPEST):
            if not path.startswith("@"):
                return path
            target, _, rest = path[1:].partition(" > ")
            own, around = self._parts.get(target.removeprefix("^"), ("", ""))
            within = around if target.startswith("^") else own
            path = " > ".join(part for part in (within, rest) if part)
        return "" if path.startswith("@") else path


def _target(node: ET.Element) -> str:
    """The named part of a form that an inheriting view changes."""
    named = re.findall(r"@name=[\"']([^\"']+)", node.get("expr") or "")
    return named[-1] if named else node.get("name") or ""


def _never_shown(node: ET.Element) -> bool:
    return node.get("invisible") in ("1", "True", "true")


def _rules(node: ET.Element) -> Iterator[str]:
    for key, said in (("invisible", "hidden if"), ("readonly", "locked if"), ("groups", "only")):
        rule = node.get(key)
        if rule and rule not in ("0", "False"):
            yield f"{said} {re.sub(r'\s+', ' ', rule)}"
