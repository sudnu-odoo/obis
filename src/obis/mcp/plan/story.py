"""The pictures of a flow follow one record: what one of them shows, the others must not
contradict. A button told as hidden in some cases is not left on the pictures of those
cases, and a value the record has on one picture is still there on the next."""

import re
from collections.abc import Mapping

from obis.mcp.anchors import name_of
from obis.mcp.scenario import Scenario, Write

from .prepare import example_values, status_shown
from .schema import NewButton, Screen, SpecPlan

_GONE = re.compile(r"\b(hidden|hides?|gone|disappears?|no longer|not (shown|seen|visible))\b", re.I)


def hide_absent_buttons(plan: SpecPlan) -> None:
    """A new button seen only in some cases is on the pictures that tell about it, and
    behind the pop-ups it may have opened; the other pictures of its form do not show it.
    Where the status decides, only pictures of its statuses show it."""
    if plan.prototype is None:
        return
    screens = [sc for s in plan.sections for sc in s.screens]
    told: dict[tuple[str | None, str], list[NewButton]] = {}
    for screen in screens:
        for b in screen.new_buttons:
            if b.invisible or b.states:
                told.setdefault((screen.model, b.label), []).append(b)
    for (model, label), buttons in told.items():
        states = {state for b in buttons for state in b.states}
        for screen in screens:
            if screen.model != model or any(b.label == label for b in screen.new_buttons):
                continue
            status = status_shown(plan.prototype, screen) if states else None
            if status in states or (status is None and _has(screen, label)):
                continue
            screen.scenario = screen.scenario or Scenario()
            screen.scenario.hide.append(label)


def _has(screen: Screen, label: str) -> bool:
    scenario = screen.scenario
    if scenario and (scenario.popup or scenario.open_form or label in scenario.clicks):
        return True
    word = re.compile(rf"\b{re.escape(label)}\b", re.IGNORECASE)
    return any(
        (note.anchor and name_of(note.anchor).casefold() == label.casefold())
        or any(word.search(line) and not _GONE.search(line) for line in note.lines)
        for note in screen.notes
    )


def values_so_far(plan: SpecPlan) -> Mapping[str, dict[str, str]]:
    """By screen name, the example values its record got on the first picture of the same
    page and the screen does not give itself. Later pictures may be other cases of that
    record, so what those add is not carried on."""
    first: dict[tuple[str | None, str], Screen] = {}
    carried: dict[str, dict[str, str]] = {}
    for screen in (sc for s in plan.sections for sc in s.screens):
        start = first.setdefault((screen.model, screen.page), screen)
        own = _given(screen)
        carried[screen.name] = {
            name: value for name, value in example_values(start).items() if name not in own
        }
    return carried


def _given(screen: Screen) -> set[str]:
    """The fields whose value the screen itself gives."""
    given = set(example_values(screen))
    if screen.scenario is not None:
        given |= set(screen.scenario.fill)
        for step in screen.scenario.steps:
            if isinstance(step.root, Write):
                given |= set(step.root.values)
    return given
