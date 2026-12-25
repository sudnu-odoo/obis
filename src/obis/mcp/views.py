"""What a model's screens hold, read from Odoo's own view definitions (`get_views`)
rather than guessed or seen on one screenshot: every field, button, tab and list
column with its label, the tab it is in, and when it is hidden."""

import contextlib
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Sequence
from typing import Any

import httpx

from obis.runtime.errors import OdooError
from obis.runtime.version import OdooVersion

from .anchors import OfKind
from .errors import ToolError
from .shots import Kind

_TIMEOUT_SECONDS = 60
_EXAMPLES = 6
_LONGEST_CONDITION = 140
_INDENT = "  "
_DEVELOPER_ONLY = "base.group_no_one"
"""The group of what only Odoo's developer mode shows: never on a user's screen."""


def _at(value: Any, *keys: str | int) -> Any:
    """`value[k1][k2]...` like serde_json's indexing: None when any step is missing."""
    for key in keys:
        if isinstance(key, int):
            if not isinstance(value, list) or key >= len(value):
                return None
        elif not isinstance(value, dict):
            return None
        value = value[key] if isinstance(key, int) else value.get(key)
    return value


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class _Tree:
    """A parsed arch with the parent links roxmltree gives and ElementTree lacks."""

    def __init__(self, text: str) -> None:
        self.root = ET.fromstring(text)
        self.parents = {child: parent for parent in self.root.iter() for child in parent}

    def ancestors(self, node: ET.Element) -> Iterator[ET.Element]:
        """`node` itself, then its parents up to the root."""
        current: ET.Element | None = node
        while current is not None:
            yield current
            current = self.parents.get(current)


def _parse(text: str) -> _Tree | None:
    try:
        return _Tree(text)
    except ET.ParseError:
        return None


def _tag(node: ET.Element) -> str:
    tag = node.tag if isinstance(node.tag, str) else ""
    return tag.rsplit("}", 1)[-1]


def _always(expr: str | None) -> bool:
    """Always hidden: never on any screen, so not worth listing."""
    return expr is not None and expr.strip() in ("1", "True", "true")


def _label(views: Any, model: str, node: ET.Element, name: str) -> str:
    """The label Odoo shows for a field: the view's `string`, else the field's own."""
    string = node.get("string")
    if string is not None:
        return string
    return _str(_at(views, "models", model, "fields", name, "string")) or name


def _in_tab(tree: _Tree, node: ET.Element) -> bool:
    return any(_tag(a) == "page" for a in tree.ancestors(node))


def _in_subview(tree: _Tree, node: ET.Element) -> bool:
    """Inside a one2many's own list or form: its fields are columns, listed with it."""
    for ancestor in list(tree.ancestors(node))[1:]:
        if ancestor is tree.root:
            return False
        if _tag(ancestor) == "field":
            return True
    return False


def _line(anchor: str, text: str, notes: Sequence[str]) -> str:
    if not notes:
        return f'{anchor} "{text}"'
    return f'{anchor} "{text}" ({"; ".join(notes)})'


def _anchor(kind: Kind, name: str) -> str:
    return str(OfKind(kind, name))


def _hidden_when(expr: str) -> str:
    """The condition on one line; the end of a long one tells a reader nothing more."""
    condition = " ".join(expr.split())
    if len(condition) > _LONGEST_CONDITION:
        condition = condition[:_LONGEST_CONDITION].rstrip() + "…"
    return f"hidden when {condition}"


def _columns(views: Any, model: str, table: ET.Element) -> list[str]:
    out = []
    for col in (c for c in table if _tag(c) == "field"):
        name = col.get("name")
        if name is None:
            continue
        if _always(col.get("column_invisible")) or _always(col.get("invisible")):
            continue
        notes = ["optional"] if col.get("optional") == "hide" else []
        if (expr := col.get("column_invisible")) is not None:
            notes.append(_hidden_when(expr))
        out.append(_line(_anchor(Kind.COLUMN, name), _label(views, model, col, name), notes))
    return out


def _button_text(views: Any, model: str, node: ET.Element) -> str:
    string = node.get("string")
    if string is not None:
        return string
    field = next((d for d in node.iter() if d is not node and _tag(d) == "field"), None)
    if field is not None:
        return _label(views, model, field, field.get("name") or "")
    words = [t.strip() for t in node.itertext() if t.strip()]
    return " ".join(words)


def _form_node(views: Any, model: str, node: ET.Element) -> list[str]:
    """What the form shows for `node`: its line, and the columns of a table under it."""
    hidden = node.get("invisible")
    notes = [] if hidden is None else [_hidden_when(hidden)]
    tag, name = _tag(node), node.get("name")
    if tag == "page":
        return [_line("tab", node.get("string") or "", notes)]
    if tag == "button" and name is not None:
        return [_line(_anchor(Kind.BUTTON, name), _button_text(views, model, node), notes)]
    if tag != "field" or name is None:
        return []
    line = _line(_anchor(Kind.FIELD, name), _label(views, model, node, name), notes)
    table = next((c for c in node if _tag(c) in ("list", "tree")), None)
    relation = _str(_at(views, "models", model, "fields", name, "relation"))
    if table is None or relation is None:
        return [line]
    return [line, *(_INDENT + column for column in _columns(views, relation, table))]


def _form(views: Any, model: str, tree: _Tree) -> list[str]:
    """The form in its own order; what a tab holds is indented under it."""
    out: list[str] = []
    for node in tree.root.iter():
        if not isinstance(node.tag, str) or _in_subview(tree, node):
            continue
        if any(_always(a.get("invisible")) for a in tree.ancestors(node)):
            continue
        indent = _INDENT if _tag(node) != "page" and _in_tab(tree, node) else ""
        lines = [indent + line for line in _form_node(views, model, node)]
        out += [line for line in lines if line not in out]
    return out


def catalog(model: str, views: Any, gated: Sequence[tuple[str, str]]) -> str:
    """The screens of `model` from a `get_views` answer, one line per thing a note can
    point at (its anchor first). `gated` lists anchors Odoo left out because they
    are only for some users or need a setting, with the setting's name."""
    out: list[str] = []
    for kind in ("form", "list"):
        arch = _str(_at(views, "views", kind, "arch"))
        tree = None if arch is None else _parse(arch)
        if tree is None:
            continue
        out.append(f"{model} {kind}:")
        out += _form(views, model, tree) if kind == "form" else _columns(views, model, tree.root)
    shown = {line.split()[0] for line in out}
    behind: dict[str, list[str]] = {}
    for anchor, setting in gated:
        if anchor not in shown:
            behind.setdefault(setting, []).append(anchor)
    out += [f'only with "{setting}": {", ".join(anchors)}' for setting, anchors in behind.items()]
    return "\n".join(out)


class Rpc:
    """Calls on the local Odoo through its standard `/jsonrpc` endpoint, as admin of
    the session's demo database."""

    def __init__(self, url: str, db: str, uid: int) -> None:
        self.url = url
        self.db = db
        self.uid = uid

    @classmethod
    def login(cls, url: str, db: str) -> "Rpc":
        rpc = cls(f"{url}/jsonrpc", db, 0)
        uid = _int(rpc._call("common", "login", [db, "admin", "admin"]))
        if uid is None:
            raise ToolError(f"Could not log in to the local Odoo ({db}).")
        rpc.uid = uid
        return rpc

    def _call(self, service: str, method: str, args: list[Any]) -> Any:
        body = {
            "jsonrpc": "2.0",
            "method": "call",
            "id": 1,
            "params": {"service": service, "method": method, "args": args},
        }
        response = httpx.post(self.url, json=body, timeout=_TIMEOUT_SECONDS)
        response.raise_for_status()
        answer = response.json()
        if isinstance(answer, dict) and "error" in answer:
            error = answer["error"]
            why = _str(_at(error, "data", "message")) or _str(_at(error, "message")) or "error"
            raise ToolError(f"Odoo answered: {why}")
        return _at(answer, "result")

    def execute(self, model: str, method: str, args: list[Any], kwargs: dict[str, Any]) -> Any:
        return self._call(
            "object", "execute_kw", [self.db, self.uid, "admin", model, method, args, kwargs]
        )


def _list_view_type(version: str) -> str:
    try:
        return OdooVersion.parse(version).list_view_type()
    except OdooError:
        return "list"


def read(rpc: Rpc, model: str, version: str) -> str:
    """The form and list of `model` as Odoo shows them to admin, plus what its views
    keep for some users or behind a setting, as one catalog."""
    kind = _list_view_type(version)
    views = rpc.execute(model, "get_views", [[[False, "form"], [False, kind]]], {})
    if kind == "tree" and isinstance(_at(views, "views"), dict):
        views["views"]["list"] = views["views"].get("tree")
    archs = rpc.execute(
        "ir.ui.view",
        "search_read",
        [[["model", "=", model], ["type", "in", ["form", kind]]]],
        {"fields": ["arch_db"]},
    )
    gated: list[tuple[str, str]] = []
    for arch in archs if isinstance(archs, list) else []:
        for anchor, group in _grouped(_str(_at(arch, "arch_db")) or ""):
            if group != _DEVELOPER_ONLY and all(a != anchor for a, _ in gated):
                gated.append((anchor, group))
    named = [(anchor, _group_name(rpc, group)) for anchor, group in gated]
    return catalog(model, views, named) + _examples(rpc, model)


def _examples(rpc: Rpc, model: str) -> str:
    """Where the model's screens are and some of its records, for the pages of a spec and
    the values of its example records."""
    lines: list[str] = []
    with contextlib.suppress(Exception):  # No `path` on actions before Odoo 18.
        found = rpc.execute(
            "ir.actions.act_window",
            "search_read",
            [[["res_model", "=", model], ["path", "!=", False]]],
            {"fields": ["path"], "limit": _EXAMPLES},
        )
        pages = [f"/odoo/{path}/<id>" for a in found if (path := _str(_at(a, "path")))]
        lines += [f"pages: {', '.join(pages)}"] if pages else []
    with contextlib.suppress(Exception):
        found = rpc.execute(
            model,
            "search_read",
            [[]],
            {"fields": ["display_name"], "limit": _EXAMPLES, "order": "id"},
        )
        records = [f'{_at(r, "id")} "{_at(r, "display_name")}"' for r in found]
        lines += [f"records: {', '.join(records)}"] if records else []
    return "".join(f"\n{line}" for line in lines)


def _group_name(rpc: Rpc, group: str) -> str:
    """The setting or access a group is, by its name."""
    module, dot, name = group.partition(".")
    if not dot:
        return group
    try:
        found = rpc.execute(
            "ir.model.data",
            "search_read",
            [[["model", "=", "res.groups"], ["module", "=", module], ["name", "=", name]]],
            {"fields": ["res_id"], "limit": 1},
        )
    except Exception:
        return group
    group_id = _int(_at(found, 0, "res_id"))
    if group_id is None:
        return group
    try:
        read_back = rpc.execute("res.groups", "read", [[group_id]], {"fields": ["name"]})
    except Exception:
        return group
    return _str(_at(read_back, 0, "name")) or group


def _grouped(arch: str) -> list[tuple[str, str]]:
    """Anchors a view keeps for some groups only, with the first group's XML id."""
    tree = _parse(arch)
    if tree is None:
        return []
    found: list[tuple[str, str]] = []
    for node in tree.root.iter():
        group = next(
            (g for g in (node.get("groups") or "").split(",") if not g.strip().startswith("!")),
            None,
        )
        name = node.get("name")
        if node.get("groups") is None or group is None or name is None:
            continue
        kind = _grouped_kind(tree, node)
        if kind is not None:
            found.append((_anchor(kind, name), group.strip()))
    return found


def _grouped_kind(tree: _Tree, node: ET.Element) -> Kind | None:
    tag = _tag(node)
    if tag == "button":
        return Kind.BUTTON
    if tag != "field":
        return None
    column = any(_tag(a) in ("list", "tree") for a in list(tree.ancestors(node))[1:])
    return Kind.COLUMN if column else Kind.FIELD
