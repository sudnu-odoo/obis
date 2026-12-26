"""What differs between two Odoo versions, read from their knowledge graphs (`graph.py`):
the models a module defines or extends, and the fields, statuses and buttons of a model."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .errors import ToolError
from .graph import Graph

MAX_NAMES = 40
"""Names listed for one kind of difference; the rest is a count."""
MAX_MODELS = 25
"""Models of a module described one by one; the others are named only."""


def compare_text(
    old: tuple[str, Graph], new: tuple[str, Graph], modules: Sequence[str], models: Sequence[str]
) -> str:
    """The differences from `old` to `new`, each a version and its graph: for the parts
    `modules` add, for whole `models`, or for what `modules` add to those models."""
    if not modules and not models:
        raise ToolError("Give one or more modules, one or more models, or both.")
    out = [f"From Odoo {old[0]} to {new[0]}.\n"]
    if not modules:
        out += [_model_changes(old, new, name, None) for name in models]
    for module in modules:
        out.append(f"\nMODULE {module}\n" + _module_changes(old, new, module, models))
    return "".join(out)


def _module_changes(
    old: tuple[str, Graph], new: tuple[str, Graph], module: str, models: Sequence[str]
) -> str:
    before, after = _models_of(old[1], module), _models_of(new[1], module)
    if not before and not after:
        raise ToolError(f"There is no module {module} in Odoo {old[0]} or {new[0]}.")
    if not before or not after:
        only = new if after else old
        return (
            f"Module {module} exists only in Odoo {only[0]}. Its models: "
            f"{_listed(after or before)}\nIt may have another name in the other version.\n"
        )
    if models:
        return "".join(_model_changes(old, new, name, module) for name in models)
    out = [
        _line(f"Models {module} no longer touches", before - after),
        _line(f"Models {module} touches now", after - before),
    ]
    changes = [
        text
        for name in sorted(before & after)
        if "\n- " in (text := _model_changes(old, new, name, module))
    ]
    out += changes[:MAX_MODELS]
    if len(changes) > MAX_MODELS:
        out.append(f"{len(changes) - MAX_MODELS} more models differ: ask for them by name.\n")
    if not changes:
        out.append("No field, status or button differs in the models both have.\n")
    return "".join(out)


def _models_of(graph: Graph, module: str) -> set[str]:
    return {name for name, model in graph["models"].items() if module in model["modules"]}


def _model_changes(
    old: tuple[str, Graph], new: tuple[str, Graph], name: str, module: str | None
) -> str:
    before, after = old[1]["models"].get(name), new[1]["models"].get(name)
    if before is None and after is None:
        raise ToolError(f"There is no model {name} in Odoo {old[0]} or {new[0]}.")
    if before is None or after is None:
        only = old if after is None else new
        return (
            f"\n{name}: only in Odoo {only[0]}.\n- Look for a new name or another flow in the "
            "other version before calling it removed or new.\n"
        )
    fields_before, fields_after = _fields(before, module), _fields(after, module)
    gone, added = set(fields_before) - set(fields_after), set(fields_after) - set(fields_before)
    changed = [
        f"- {field}: {fields_before[field]} -> {fields_after[field]}\n"
        for field in sorted(set(fields_before) & set(fields_after))
        if fields_before[field].differs_from(fields_after[field])
    ]
    text = (
        f"\n{name}:\n"
        + _line("- Fields gone", {f"{f} {fields_before[f]}" for f in gone})
        + _line("- Fields new", {f"{f} {fields_after[f]}" for f in added})
        + "".join(changed[:MAX_NAMES])
        + _line("- Buttons gone", _buttons(before, module) - _buttons(after, module))
        + _line("- Buttons new", _buttons(after, module) - _buttons(before, module))
    )
    return text if "\n- " in text else f"\n{name}: no field, status or button differs.\n"


@dataclass(frozen=True, slots=True)
class _Field:
    type: str | None
    relation: str | None
    label: str | None
    choices: tuple[str, ...]

    def __str__(self) -> str:
        text = self.type or "?"
        if self.relation:
            text += f" ({self.relation})"
        if self.label:
            text += f' "{self.label}"'
        return f"{text} [{', '.join(self.choices)}]" if self.choices else text

    def differs_from(self, other: "_Field") -> bool:
        # A value the source computes is not in the graph: unknown is not a difference.
        pairs = (
            (self.type, other.type),
            (self.relation, other.relation),
            (self.label, other.label),
            (self.choices, other.choices),
        )
        return any(a and b and a != b for a, b in pairs)


def _fields(model: dict[str, Any], module: str | None) -> dict[str, _Field]:
    """Each field as the modules that add it define it."""
    out: dict[str, _Field] = {}
    for name, definitions in model["fields"].items():
        own = [d for d in definitions if module is None or d.get("module") == module]
        if own:
            out[name] = _field(own)
    return out


def _field(definitions: Sequence[dict[str, Any]]) -> _Field:
    # A module extending a field repeats only what it changes: the first value counts.
    def first(key: str) -> Any:
        return next((d[key] for d in definitions if d.get(key)), None)

    choices = sorted({c for d in definitions for c in d.get("choices") or [] if c})
    return _Field(first("type"), first("relation"), first("string"), tuple(choices))


def _buttons(model: dict[str, Any], module: str | None) -> set[str]:
    return {
        f'{name} "{label}"' if label else name
        for view in model["views"]
        if module is None or view.get("module") == module
        for name, label in view["buttons"]
        if name
    }


def _line(title: str, names: set[str]) -> str:
    return f"{title}: {_listed(names)}\n" if names else ""


def _listed(names: set[str]) -> str:
    shown = sorted(names)[:MAX_NAMES]
    rest = len(names) - len(shown)
    return "; ".join(shown) + (f"; and {rest} more" if rest else "")
