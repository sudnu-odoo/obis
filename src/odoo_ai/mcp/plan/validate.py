"""Plan mistakes refused before any screenshot, and wording that reads like code."""

import itertools
import re
from collections.abc import Sequence

from odoo_ai.mcp import proto, scenario
from odoo_ai.mcp.errors import ToolError

from .schema import FieldPlace, NoteSide, Section, SpecPlan

MAX_NOTE_LINES = 5
"""A note lists the rules of one element (invisible, read-only, domain, auto fill,
formula...), so it may be longer than a line or two."""

MAX_TEXT_LINES = 2

_CODE = ("()", "record.", "self.", "env[")
_OPERATORS = ("==", "!=", ">=", "<=", " < ", "[(", "('", "&&", "||")
_HOW_BUILT = (
    "automation rule",
    "server action",
    "scheduled action",
    "odoo online",
    "odoo.sh",
    "base_automation",
    "ir.actions",
)
_INTERNAL_PREFIXES = ("action_", "button_", "print_", "group_", "_compute", "_onchange")
_INTERNAL_PARTS = (".report_", ".action_", ".group_")
_WORD_BREAK = re.compile(r"[^A-Za-z0-9_.]")


def validate(plan: SpecPlan) -> None:
    """Plan mistakes found before any screenshot is taken."""
    if not plan.sections:
        raise ToolError("Give at least one section.")
    if plan.prototype is not None:
        proto.validate(plan.prototype)
    names = _validate_screens(plan)
    for link in plan.links:
        for end in (link.from_, link.to):
            if end not in names:
                raise ToolError(f'The link refers to "{end}", which is not a screen name.')
    for section in plan.sections:
        _validate_section(section)


def _validate_screens(plan: SpecPlan) -> list[str]:
    new_models = [m.model for m in plan.prototype.models] if plan.prototype else []
    names: list[str] = []
    for screen in (sc for s in plan.sections for sc in s.screens):
        if screen.name in names:
            raise ToolError(f'Two screens are called "{screen.name}": give each a unique name.')
        names.append(screen.name)
        if screen.scenario is not None:
            scenario.validate(screen.model, screen.page, screen.scenario)
        if screen.page.startswith("model:"):
            model = screen.page.removeprefix("model:").split("/")[0]
            if model not in new_models:
                raise ToolError(
                    f'Screen "{screen.name}" shows {model}, which is not a new model of the '
                    "prototype."
                )
        for f in screen.new_fields:
            if f.place == FieldPlace.OTHER:
                raise ToolError(
                    f'New field {f.technical} has an unknown place: use "below" or "right".'
                )
    return names


def _validate_section(section: Section) -> None:
    if len(section.text) > MAX_TEXT_LINES:
        raise ToolError(
            f'Section "{section.title}" has {len(section.text)} lines of text: keep it to '
            f"{MAX_TEXT_LINES}."
        )
    for screen in section.screens:
        for note in screen.notes:
            if note.side == NoteSide.OTHER:
                raise ToolError(
                    f'A note on screen "{screen.name}" has an unknown side: use left or right.'
                )
            if len(note.lines) > MAX_NOTE_LINES:
                raise ToolError(
                    f'A note on screen "{screen.name}" has {len(note.lines)} lines: keep each '
                    f"note to {MAX_NOTE_LINES} lines (split it or shorten it)."
                )


def plain(lines: Sequence[str]) -> None:
    """Business words, not code: the reader is a business analyst and a developer who
    knows Odoo, so "cancel this quotation", not "action_cancel()"."""
    for line in lines:
        _plain_line(line)


def _plain_line(line: str) -> None:
    if any(c in line for c in _CODE):
        raise ToolError(
            f'"{line}" reads like code: write it in business words (e.g. "cancel this quotation").'
        )
    expression = any(op in line for op in _OPERATORS) or compares(line)
    lower = line.lower()
    words = next((w for w in _HOW_BUILT if w in lower), None)
    if words is not None:
        raise ToolError(
            f'"{line}" says how it is built ({words}): the drawing shows what the user sees '
            "and does. Say how it is built in the chat."
        )
    name = next((w for w in _WORD_BREAK.split(line) if _is_internal(w)), None)
    if name is not None:
        raise ToolError(
            f'"{line}" names "{name}": only models and fields keep technical names. Say the '
            "button, report or setting by its label."
        )
    if expression:
        raise ToolError(
            f'"{line}" is a code expression: say it in plain words for consultants and sales '
            '(e.g. "cannot be changed once Approved", "only products that can be purchased"); '
            "field names in brackets are fine."
        )


def _is_internal(word: str) -> bool:
    return word.startswith(_INTERNAL_PREFIXES) or any(p in word for p in _INTERNAL_PARTS)


def compares(line: str) -> bool:
    """Whether " > " compares two things rather than walk a menu path such as
    "Employees > Departments" (a capitalised word on both sides)."""
    parts = line.split(" > ")
    return any(
        not (_menu(_last_word(before)) and _menu(_first_word(after)))
        for before, after in itertools.pairwise(parts)
    )


def _last_word(text: str) -> str:
    words = text.split()
    return words[-1] if words else ""


def _first_word(text: str) -> str:
    words = text.split()
    return words[0] if words else ""


def _menu(word: str) -> bool:
    return bool(word) and word[0].isupper()
