"""What people read on Odoo's screens, with where it is: menus with their path, settings
with their app and section, fields, buttons, tabs and filters."""

import ast
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace

from .files import SourceFile
from .pieces import model_name
from .places import PlaceReader

_SETTINGS = "res.config.settings"
_RELATIONS = frozenset({"Many2one", "One2many", "Many2many", "Many2oneReference"})
_LONGEST = 400
_DEEPEST_MENU = 8


@dataclass(frozen=True, slots=True)
class Label:
    kind: str
    """menu, setting, field, button, tab, filter, or action: one in a list's Actions menu."""
    module: str
    name: str
    """The technical name, to look further with; never for the person."""
    label: str
    path: str = ""
    info: str = ""


@dataclass(slots=True)
class _Menu:
    module: str
    name: str = ""
    parent: str = ""
    action: str = ""
    groups: str = ""


@dataclass(slots=True)
class LabelReader:
    """Reads files one by one; menus and settings are only complete at the end, as one
    module's menu can sit in another's."""

    _labels: list[Label] = field(default_factory=list)
    _shown_as: dict[str, set[str]] = field(default_factory=dict)
    """How views word a field, when not by its own label."""
    _sections: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Each part of the settings page by its id: where it is, and what it is in."""
    _links: dict[str, str] = field(default_factory=dict)
    """The model a field points to: `sale.order.company_id` -> `res.company`."""
    _related: dict[str, str] = field(default_factory=dict)
    """A field without a label of its own that takes another's: name -> path to it."""
    _menus: dict[str, _Menu] = field(default_factory=dict)
    _actions: dict[str, tuple[str, str]] = field(default_factory=dict)
    _places: PlaceReader = field(default_factory=PlaceReader)

    def read(self, file: SourceFile) -> None:
        if file.is_front_end:
            return
        if file.path.suffix == ".py":
            self._read_python(file)
        elif file.path.suffix == ".xml":
            try:
                root = ET.fromstring(file.text().encode())
            except ET.ParseError:
                return
            self._read_xml(file.module, root)

    def labels(self) -> Iterator[Label]:
        self._name_related_fields()
        own = {
            one.name.removeprefix(f"{_SETTINGS}."): one
            for one in self._labels
            if one.kind == "field" and one.name.startswith(f"{_SETTINGS}.")
        }
        for one in self._labels:
            if one.kind == "setting":
                named = _named_after_field(one, own)
                yield replace(named, path=self._whole_section(named.path))
            else:
                yield self._placed(self._as_shown(one) if one.kind == "field" else one)
        for xml_id, menu in self._menus.items():
            path = self._menu_path(xml_id)
            _, model = self._actions.get(menu.action, ("", ""))
            seen_by = f"seen by {menu.groups}" if menu.groups else ""
            info = " ".join(part for part in (model, seen_by) if part)
            yield Label("menu", menu.module, xml_id, path[-1], " > ".join(path), info)

    def _read_settings(self, module: str, node: ET.Element, section: str) -> None:
        """The settings under `node`; `section` is the app and the title above them. In a
        module that adds to another's page it starts with the part it goes in, as `@id`, or
        beside, as `@^id`."""
        classes = (node.get("class") or "").split()
        extends = node.tag == "xpath" or node.get("position") is not None
        around = section
        if extends:
            beside = node.get("position") in ("after", "before", "replace")
            target = _target(node)
            section = f"@{'^' if beside else ''}{target}" if target else ""
        elif node.tag in ("app", "block") or "app_settings_block" in classes:
            title = node.get("title") or node.get("string") or node.get("data-string") or ""
            section = " > ".join(part for part in (section, title) if part)
        for key in ("id", "name", "data-key"):
            if not extends and node.get(key):
                self._sections.setdefault(node.get(key, ""), (section, around))
        if not extends and (node.tag == "setting" or "o_setting_box" in classes):
            self._labels.append(_setting(module, node, section))
            return
        titled = section
        for child in node:
            if child.tag == "h2":
                titled = " > ".join(part for part in (section, _text(child)) if part)
            self._read_settings(module, child, titled)

    def _whole_section(self, section: str) -> str:
        """The section with the part of another module's page it is added to."""
        for _ in range(_DEEPEST_MENU):
            if not section.startswith("@"):
                break
            target, _, rest = section[1:].partition(" > ")
            own, around = self._sections.get(target.removeprefix("^"), ("", ""))
            within = around if target.startswith("^") else own
            section = " > ".join(part for part in (within, rest) if part)
        return section

    def _name_related_fields(self) -> None:
        """A field that shows another's value has its label too, as Odoo does."""
        known = {one.name: one for one in self._labels if one.kind == "field"}
        for at, one in enumerate(self._labels):
            if one.kind == "field" and one.name in self._related:
                source = known.get(self._end_of(one.name))
                if source is not None:
                    info = one.info or source.info
                    self._labels[at] = replace(one, label=source.label, info=info)

    def _end_of(self, name: str) -> str:
        """The field a related one ends at, by the links on its path."""
        for _ in range(_DEEPEST_MENU):
            path = self._related.get(name)
            if path is None:
                return name
            model = name.rpartition(".")[0]
            *links, last = path.split(".")
            for link in links:
                model = self._links.get(f"{model}.{link}", "")
            name = f"{model}.{last}"
        return name

    def _read_python(self, file: SourceFile) -> None:
        for name, call in _fields(file):
            given = {k.arg: k.value for k in call.keywords if k.arg}
            first = call.args[0] if call.args else None
            assert isinstance(call.func, ast.Attribute)
            kind = call.func.attr
            if kind in _RELATIONS:
                self._links.setdefault(name, _string(given.get("comodel_name") or first))
            label = _string(given.get("string"))
            if not label and kind not in _RELATIONS and kind != "Selection":
                label = _string(first)
            if not label and (related := _string(given.get("related"))):
                self._related.setdefault(name, related)
            info = _plain(f"{_string(given.get('help'))}{_options(given, first)}")
            label = label or _default_label(name.rpartition(".")[2])
            self._labels.append(Label("field", file.module, name, label, "", info))

    def _as_shown(self, one: Label) -> Label:
        """With the names people see for it on the screens, which are the ones to use."""
        others = sorted(self._shown_as.get(one.name, set()) - {one.label})
        if not others:
            return one
        return replace(one, info=_plain(f"On some screens: {'; '.join(others[:5])}. {one.info}"))

    def _placed(self, one: Label) -> Label:
        """With its tab and section on the form, and when it shows."""
        place = self._places.place(one.name)
        if place is None:
            return one
        rules = f"[{place.rules}] " if place.rules else ""
        path = " > ".join(part for part in ("form", place.path) if part)
        return replace(one, path=path, info=_plain(f"{rules}{one.info}"))

    def _menu_path(self, xml_id: str) -> list[str]:
        path: list[str] = []
        while xml_id in self._menus and len(path) < _DEEPEST_MENU:
            menu = self._menus[xml_id]
            path.insert(0, menu.name or self._actions.get(menu.action, ("?", ""))[0] or "?")
            xml_id = menu.parent
        return path

    def _read_xml(self, module: str, root: ET.Element) -> None:
        nested = {child for menu in root.iter("menuitem") for child in menu.findall("menuitem")}
        for menu in root.iter("menuitem"):
            if menu not in nested:
                self._read_menu(module, menu, "")
        for record in root.iter("record"):
            values = {f.get("name", ""): f for f in record.findall("field")}
            model = record.get("model", "")
            if model.startswith("ir.actions."):
                name, on = (_text(values.get(key)) for key in ("name", "res_model"))
                xml_id = _full_id(module, record.get("id", ""))
                self._actions[xml_id] = (name, on)
                if (bound := values.get("binding_model_id")) is not None and name:
                    where = (bound.get("ref") or "").rpartition("model_")[2].replace("_", " ")
                    self._labels.append(Label("action", module, xml_id, name, f"Actions, {where}"))
            elif model == "ir.ui.view" and "arch" in values:
                arch, on = values["arch"], _text(values.get("model"))
                if on == _SETTINGS:
                    self._read_settings(module, arch, "")
                    continue
                self._labels.extend(_on_view(module, on, arch))
                self._places.read(on, arch)
                for shown in arch.iter("field"):
                    if label := shown.get("string"):
                        self._shown_as.setdefault(f"{on}.{shown.get('name')}", set()).add(label)

    def _read_menu(self, module: str, item: ET.Element, parent: str) -> None:
        xml_id = _full_id(module, item.get("id", ""))
        menu = self._menus.setdefault(xml_id, _Menu(module))
        menu.name = item.get("name") or menu.name
        menu.parent = _full_id(module, item.get("parent", "")) or parent or menu.parent
        menu.action = _full_id(module, item.get("action", "")) or menu.action
        menu.groups = item.get("groups") or menu.groups
        for child in item.findall("menuitem"):
            self._read_menu(module, child, xml_id)


def _full_id(module: str, xml_id: str) -> str:
    return xml_id if not xml_id or "." in xml_id else f"{module}.{xml_id}"


def _text(node: ET.Element | None) -> str:
    return _plain(" ".join(node.itertext())) if node is not None else ""


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:_LONGEST]


def _target(node: ET.Element) -> str:
    """The id of the part of a page that an inheriting view changes."""
    named = re.findall(r"@(?:id|name|data-key)=[\"']([^\"']+)", node.get("expr") or "")
    return named[-1] if named else node.get("id") or node.get("name") or ""


def _setting(module: str, node: ET.Element, section: str) -> Label:
    names = [f.get("name", "") for f in node.iter("field")]
    written = [label.get("string") or _text(label) for label in node.iter("label")]
    label = node.get("string") or next(filter(None, written), "")
    paid = any(f.get("widget") == "upgrade_boolean" for f in node.iter("field"))
    info = f"{node.get('help') or ''} {_text(node)}{' Needs Enterprise.' if paid else ''}"
    return Label("setting", module, ", ".join(filter(None, names)), label, section, _plain(info))


def _named_after_field(setting: Label, fields: Mapping[str, Label]) -> Label:
    """A setting without words of its own shows its field's."""
    known = [fields[name] for name in setting.name.split(", ") if name in fields]
    if not known:
        return setting
    info = _plain(f"{setting.info} {known[0].info}")
    return replace(setting, label=setting.label or known[0].label, info=info)


def _on_view(module: str, model: str, arch: ET.Element) -> Iterator[Label]:
    kinds = {"button": "button", "page": "tab", "filter": "filter"}
    for node in arch.iter():
        kind, label = kinds.get(str(node.tag)), node.get("string")
        if kind and label:
            info = _plain(node.get("title") or node.get("help") or "")
            yield Label(kind, module, f"{model}.{node.get('name') or ''}", label, "", info)


def _fields(file: SourceFile) -> Iterator[tuple[str, ast.Call]]:
    """Every `model.field` a file defines, with how it is defined."""
    try:
        tree = ast.parse(file.text())
    except (SyntaxError, ValueError):
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or (model := model_name(node)) is None:
            continue
        for part in node.body:
            if (
                isinstance(part, ast.Assign)
                and isinstance(part.targets[0], ast.Name)
                and isinstance(part.value, ast.Call)
                and isinstance(part.value.func, ast.Attribute)
                and isinstance(part.value.func.value, ast.Name)
                and part.value.func.value.id == "fields"
            ):
                yield f"{model}.{part.targets[0].id}", part.value


def _options(given: Mapping[str, ast.expr], first: ast.expr | None) -> str:
    choices = given.get("selection") or given.get("selection_add") or first
    if not isinstance(choices, ast.List):
        return ""
    named = [c.elts[1] for c in choices.elts if isinstance(c, ast.Tuple) and len(c.elts) > 1]
    return f" Options: {'; '.join(filter(None, map(_string, named)))}." if named else ""


def _default_label(name: str) -> str:
    """What Odoo shows for a field nobody named."""
    return name.removesuffix("_ids").removesuffix("_id").replace("_", " ").title()


def _string(node: ast.expr | None) -> str:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""
