"""A whole spec described as content (sections, screens, notes, new fields, tests) and
laid out by code: the assistant decides what to say, never where it goes. One plan
replaces dozens of drawing calls, and nothing can overlap by accident."""

from collections.abc import Mapping

from obis.excalidraw import Scene
from obis.mcp.errors import ToolError, error_text

from .asked import forgotten
from .change import SpecChange, apply_changes
from .geometry import crossing_arrows, overlapping_arrows
from .layout import draw, screens
from .prepare import (
    auto_prototype,
    button_lines,
    example_values,
    field_rules,
    heal,
    needs_chatter,
    noted_names,
    wanted_fields,
)
from .schema import (
    FieldPlace,
    Link,
    NewButton,
    NewField,
    Note,
    NoteSide,
    Report,
    Screen,
    Section,
    ShotData,
    SpecBuildParams,
    SpecPlan,
)
from .sight import place_in_sight
from .story import hide_absent_buttons, values_so_far
from .tell import tell_new_models
from .truth import contradictions
from .validate import plain, too_long, validate

TAG = "spec_build"
"""Elements made by the builder carry this tag, so a new plan replaces them."""

__all__ = [
    "TAG",
    "FieldPlace",
    "Link",
    "NewButton",
    "NewField",
    "Note",
    "NoteSide",
    "Report",
    "Screen",
    "Section",
    "ShotData",
    "SpecBuildParams",
    "SpecChange",
    "SpecPlan",
    "apply_changes",
    "auto_prototype",
    "build",
    "contradictions",
    "crossing_arrows",
    "example_values",
    "forgotten",
    "heal",
    "hide_absent_buttons",
    "needs_chatter",
    "noted_names",
    "overlapping_arrows",
    "place_in_sight",
    "screens",
    "tell_new_models",
    "validate",
    "values_so_far",
    "wanted_fields",
]


def build(scene: Scene, plan: SpecPlan, shots: Mapping[str, ShotData]) -> Report:
    """Replace what an earlier plan built with the layout of this one. Elements the user
    or the assistant added by hand are kept (below the new spec when they were there)."""
    validate(plan)
    wording = _wording_warnings(plan)
    old = scene.tagged(TAG)
    if old:
        scene.delete(old)
    b = draw(scene, plan, shots)
    for element_id in list(b.made):
        b.scene.tag(element_id, TAG)
    scene.prune()
    if b.missing:
        raise ToolError(f"Not built: {' '.join(b.missing)}")
    b.check_layout()
    for element_id in b.made:
        hits = b.scene.overlapping(element_id)
        if hits:
            b.warnings.append(f"{element_id} overlaps {', '.join(hits)}: shorten that text.")
    return Report(elements=len(b.made), warnings=wording + b.warnings)


def _wording_warnings(plan: SpecPlan) -> list[str]:
    """Wording is checked but never blocks the build: a rewrite of the whole plan costs
    far more than a note to improve."""
    groups: list[list[str]] = [plan.context]
    groups.extend(s.text for s in plan.sections)
    every = screens(plan)
    groups.extend(n.lines for sc in every for n in sc.notes)
    groups.extend(f.rules for f in (plan.prototype.fields if plan.prototype else ()))
    for sc in every:
        groups.extend(field_rules(f) for f in sc.new_fields)
        groups.extend(button_lines(b) for b in sc.new_buttons)
    found = too_long(plan)
    for line in (line for group in groups for line in group):
        try:
            plain([line])
        except ToolError as e:
            found.append(error_text(e))
    return found
