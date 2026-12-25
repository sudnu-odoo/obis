"""Small corrections to the plan built last, so the assistant does not write a long plan
again to fix one line of it."""

from typing import Any

from pydantic import Field

from obis.mcp.errors import ToolError
from obis.mcp.schema import ToolModel

_NAMES = ("name", "model", "technical", "label", "title", "anchor")
"""What an item of a list can be called by, instead of its place."""

_AT_END = "+"


class Change(ToolModel):
    at: str = Field(
        description="Where in the plan, parts joined by /: a key, an item's place (0 is the "
        'first) or its\nname, technical name, label or title, "+" to add an item at the end. '
        '"screens/<name>"\nfinds a screen in any section. E.g. "screens/loan_form/notes/0/'
        'lines",\n"screens/loan_form/new_fields/partner_id/type", "prototype/fields/+", '
        '"tests/2".'
    )
    value: Any = Field(
        default=None, description="What goes there: a text, a list or an object, as in the plan."
    )
    remove: bool = Field(default=False, description="Take it out instead.")


class SpecChange(ToolModel):
    changes: list[Change] = Field(description="Every correction, applied in order.")


def apply_changes(plan: dict[str, Any], changes: list[Change]) -> None:
    """Correct `plan` (as JSON) in place."""
    for change in changes:
        _apply(plan, change)


def _apply(plan: dict[str, Any], change: Change) -> None:
    parts = [p.strip() for p in change.at.strip("/").split("/")]
    node: Any = plan
    if parts[0] == "screens":
        node = _screens_with(plan, parts[1] if len(parts) > 1 else "", change.at)
        parts = parts[1:]
    for part in parts[:-1]:
        node = _step(node, part, change.at)
    _put(node, parts[-1], change)


def _screens_with(plan: dict[str, Any], name: str, at: str) -> list[Any]:
    """The screens of the section that has the screen `name`."""
    every = [s.get("screens", []) for s in plan.get("sections", [])]
    for screens in every:
        if any(sc.get("name") == name for sc in screens):
            return screens
    names = ", ".join(_called(sc) for screens in every for sc in screens)
    raise ToolError(f'"{at}": no screen is called "{name}". There are: {names}.')


def _step(node: Any, part: str, at: str) -> Any:
    if isinstance(node, dict):
        if node.get(part) is None:
            raise ToolError(f'"{at}": there is no "{part}" there.{_hint(node)}')
        return node[part]
    if isinstance(node, list):
        return node[_place(node, part, at)]
    raise ToolError(f'"{at}": nothing goes inside a text or a number.')


def _put(node: Any, part: str, change: Change) -> None:
    if isinstance(node, dict):
        if change.remove:
            node.pop(part, None)
        else:
            node[part] = change.value
    elif isinstance(node, list) and part == _AT_END and not change.remove:
        node.append(change.value)
    elif isinstance(node, list):
        place = _place(node, part, change.at)
        if change.remove:
            del node[place]
        else:
            node[place] = change.value
    else:
        raise ToolError(f'"{change.at}": nothing goes inside a text or a number.')


def _place(items: list[Any], part: str, at: str) -> int:
    if part.isdecimal():
        if int(part) < len(items):
            return int(part)
        raise ToolError(f'"{at}": the list has {len(items)} items, counted from 0.')
    for key in _NAMES:
        for i, item in enumerate(items):
            if isinstance(item, dict) and item.get(key) == part:
                return i
    called = [_called(item) for item in items if isinstance(item, dict)]
    raise ToolError(f'"{at}": no item is called "{part}". There are: {", ".join(called)}.')


def _called(item: dict[str, Any]) -> str:
    return next((str(item[key]) for key in _NAMES if item.get(key)), "?")


def _hint(node: dict[str, Any]) -> str:
    return f" There are: {', '.join(k for k, v in node.items() if v is not None)}."
