"""A whole spec described as content (sections, screens, notes, new fields, tests) and
laid out by code: the assistant decides what to say, never where it goes. One plan
replaces dozens of drawing calls, and nothing can overlap by accident."""

from collections.abc import Mapping

from odoo_ai.excalidraw import Scene
from odoo_ai.mcp.errors import ToolError, error_text

from .geometry import crossing_arrows, overlapping_arrows
from .layout import Hints, draw, screens
from .prepare import (
    auto_prototype,
    button_lines,
    field_rules,
    heal,
    needs_chatter,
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
from .style import BODY, HEADING, SECTION_GAP
from .validate import plain, validate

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
    "SpecPlan",
    "auto_prototype",
    "build",
    "crossing_arrows",
    "heal",
    "needs_chatter",
    "overlapping_arrows",
    "screens",
    "validate",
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
    b, y = draw(scene, plan, shots, _hints(scene, plan, shots), 0.0)
    if plan.tests:
        y = b.text("Test cases", 0.0, y + SECTION_GAP, HEADING, None) + 12.0
        lines = [f"[ ] {i}. {t.strip()}" for i, t in enumerate(plan.tests, start=1)]
        b.text("\n".join(lines), 0.0, y, BODY, None)
    for element_id in list(b.made):
        b.scene.tag(element_id, TAG)
    if b.missing:
        raise ToolError(f"Not built: {' '.join(b.missing)}")
    b.check_layout()
    for element_id in b.made:
        hits = b.scene.overlapping(element_id)
        if hits:
            b.warnings.append(f"{element_id} overlaps {', '.join(hits)}: shorten that text.")
    return Report(elements=len(b.made), warnings=wording + b.warnings)


def _hints(scene: Scene, plan: SpecPlan, shots: Mapping[str, ShotData]) -> Hints:
    """Passes on a copy learn where things land: the first how wide each screen's left
    column is (stacked screens then line up), the second, lined up, which side each
    link takes and where it enters a screen. The real one keeps notes off those spots."""

    def probe(hints: Hints) -> Hints:
        b, _ = draw(scene.copy(), plan, shots, hints, 0.0)
        return b.learnt

    first = probe(Hints())
    stacked = [sc for s in plan.sections if not s.horizontal for sc in s.screens]
    widest = max([0.0, *(first.left[sc.name] for sc in stacked if sc.name in first.left)])
    aligned = Hints(left={sc.name: widest for sc in stacked})
    second = probe(Hints(left=dict(aligned.left)))
    return Hints(left=aligned.left, legs=second.legs, sides=second.sides)


def _wording_warnings(plan: SpecPlan) -> list[str]:
    """Wording is checked but never blocks the build: a rewrite of the whole plan costs
    far more than a note to improve."""
    groups: list[list[str]] = [plan.context]
    groups.extend(s.text for s in plan.sections)
    every = screens(plan)
    groups.extend(n.lines for sc in every for n in sc.notes)
    for sc in every:
        groups.extend(field_rules(f) for f in sc.new_fields)
        groups.extend(button_lines(b) for b in sc.new_buttons)
    found = []
    for line in (line for group in groups for line in group):
        try:
            plain([line])
        except ToolError as e:
            found.append(error_text(e))
    return found
