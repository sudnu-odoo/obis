"""The plan as the assistant writes it, and what building it needs and gives."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import AliasChoices, Field, PrivateAttr

from ..proto import Prototype
from ..scenario import Scenario
from ..schema import U32, ToolModel, optional
from ..shots import Element, ShotProblem


class NoteSide(Enum):
    """The side of the screenshot a note goes on."""

    LEFT = "left"
    RIGHT = "right"
    # Any other word: dropped by `heal`, refused by `validate`.
    OTHER = "other"

    @classmethod
    def _missing_(cls, value: object) -> "NoteSide":
        return cls.OTHER

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        return _words_schema(cls, ["left", "right"])


class FieldPlace(Enum):
    """Where a new field goes next to its `near` field."""

    BELOW = "below"
    RIGHT = "right"
    # Any other word: dropped by `heal`, refused by `validate`.
    OTHER = "other"

    @classmethod
    def _missing_(cls, value: object) -> "FieldPlace":
        return cls.OTHER

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        return _words_schema(cls, ["below", "right"])


def _words_schema(cls: type[Enum], words: list[str]) -> dict[str, Any]:
    """The schema schemars writes for an enum with a skipped catch-all variant."""
    return {"description": cls.__doc__, "oneOf": [{"enum": words, "type": "string"}]}


class Link(ToolModel):
    from_: str = Field(alias="from", description="Screen name the arrow starts from.")
    to: str = Field(description="Screen name it points to.")
    label: str | None = optional("""The rule it carries, e.g. "partner_id = the user's partner".""")
    from_anchor: str | None = Field(
        default=None,
        description="Start the arrow on this element of the `from` screen (e.g. the button that "
        "is\nclicked) instead of the screen's edge.",
    )
    to_anchor: str | None = Field(
        default=None, description="End the arrow on this element of the `to` screen."
    )


class NewField(ToolModel):
    near: str = Field(
        default="",
        description='Technical name of the existing field it goes next to, e.g. "validity_date".',
    )
    tab: str | None = Field(
        default=None,
        description='Or a new tab it goes in, by its label, e.g. "Approval" (made after the\n'
        "form's last tab, with the other new fields of that tab).",
    )
    place: FieldPlace | None = optional('"below" (default) or "right" of that field.')
    label: str = Field(description='Label as the user will see it, e.g. "Delivery Deadline".')
    value: str | None = optional(
        'Always give it: the example value it shows, e.g. "12/20/2026"; in a list one per row,\n'
        'e.g. "Low | High | Low".'
    )
    technical: str = Field(description='Technical name, e.g. "x_delivery_deadline".')
    field_type: str = Field(
        alias="type",
        description='Field type, e.g. "date", "many2one (res.partner)", \n'
        '"one2many (loan.line)", "selection (Draft, Approved)"; a column of the screen\'s\n'
        'lines: "float on x_loan_line".',
    )
    required: str | None = Field(
        default=None,
        description="Its rules, each optional, in plain words for consultants and sales (never "
        'code\nexpressions): required "once Submitted", default "today", invisible "while in\n'
        'Draft", readonly "once Approved", domain "only products that can be purchased",\n'
        'compute "unit price x quantity".',
    )
    default: str | None = None
    invisible: str | None = None
    readonly: str | None = None
    domain: str | None = None
    compute: str | None = None
    extra: str | None = optional(
        'More short lines if really needed, e.g. "Auto fill from [Purchase Order].[Vendor]".'
    )
    _derived: bool = PrivateAttr(default=False)

    @property
    def derived(self) -> bool:
        """Told from the prototype by the tool, not written by the assistant: when it is
        not on the picture that is a warning, not a mistake to correct."""
        return self._derived

    def as_derived(self) -> "NewField":
        self._derived = True
        return self


class NewButton(ToolModel):
    label: str = Field(
        description='Text on the button, e.g. "Ask Approval". On a screen showing a list it is a '
        "bulk\nbutton, seen over the list once rows are ticked: the tool ticks them."
    )
    after: str | None = Field(
        default=None,
        description='Header button: the existing button it comes after, e.g. "action_confirm".\n'
        "Not needed on a new model's form.",
    )
    smart: bool = Field(
        default=False,
        description="A smart button (top right) instead, with an example count `value`.",
    )
    value: str | None = None
    states: list[str] = Field(
        default_factory=list,
        description='On a new model with a status: the statuses it is seen in, e.g. ["Draft"].\n'
        "The other screens then do not show it, and the note says it.",
    )
    method: str | None = Field(
        default=None, description='The method it calls, e.g. "action_ask_approval".'
    )
    invisible: str | None = Field(
        default=None, description='When it is hidden, in plain words, e.g. "except in Draft".'
    )
    action: str | None = Field(
        default=None,
        description='What a click does, in plain words, e.g. "status becomes To Approve, the '
        'team leader gets an activity".',
    )
    lines: list[str] = Field(default_factory=list, description="More rule lines if needed.")


class Note(ToolModel):
    side: NoteSide | None = Field(
        default=None,
        description='"left" or "right" (default) of the screenshot: put a note on the side of '
        "what it\npoints at, so arrows stay short.",
    )
    lines: list[str] = Field(description="The note, one short idea per line.")
    anchor: str | None = optional(
        'What it is about on the screenshot (e.g. "button:action_confirm", "row:validity_date",\n'
        '"Expiration", "item:Office B" for a choice of an opened list or something crossed out);\n'
        "the note gets an arrow to it. Leave out for a general note."
    )
    outline: bool | None = optional("Outline what the anchor names in red (default true).")


class Screen(ToolModel):
    condition: str | None = Field(
        default=None,
        description='The case or condition this screen shows, in orange above it, e.g. "IF '
        'APPROVED",\n"CASE 2: created from a purchase order", "IF Unlock = TRUE".',
    )
    scenario: Scenario | None = Field(
        default=None,
        description="Put a copy of the record in the state this screen shows before taking it "
        "(the\noriginal demo record is never changed): call its buttons, set values, schedule\n"
        "activities, open a pop-up. Needs `model` and a page ending with the record id.",
    )
    tab: str | None = optional(
        "Show only this tab of the form, by its label, cut out with its whole table; notes "
        "and new\nfields are then those of the tab. A new model's tabs get their pictures by "
        "themselves."
    )
    name: str = Field(
        description='Short unique name, e.g. "quotation_form"; also the screenshot\'s file name.'
    )
    page: str = Field(
        description='Path on the local Odoo, e.g. "/odoo/sales/3" or '
        '"/report/html/sale.report_saleorder/3";\nfor a prototype\'s new model "model:x_name" '
        '(its list) or "model:x_name/new".'
    )
    model: str | None = optional('Model shown, e.g. "sale.order"; written above the screenshot.')
    caption: str | None = optional(
        'Short caption above it, e.g. "CURRENT", "EXPECTED", "Step 2: validate the delivery".'
    )
    width: U32 | None = optional("Browser size in pixels (default 1440 x 900).")
    height: U32 | None = optional()
    notes: list[Note] = Field(
        default_factory=list, description="Red notes on existing parts of the screen."
    )
    new_fields: list[NewField] = Field(
        default_factory=list,
        description="Fields, columns or buttons that do not exist yet, drawn where they will "
        "appear.",
    )
    new_buttons: list[NewButton] = Field(
        default_factory=list,
        description="Buttons that do not exist yet: created on the screen's form for the\n"
        "screenshot, then outlined with their note.",
    )


class Section(ToolModel):
    title: str = Field(
        description="One requirement or business flow, in one plain frame; numbered for you,\n"
        'e.g. "Revise a quotation".'
    )
    menu: str | None = optional(
        'The menu or separate flow it belongs to, e.g. "Loan", "Return". Sections of the\n'
        "same one go down the page; each other one starts a new column beside it, with this as\n"
        "its big title. Leave out in a spec about one flow."
    )
    text: list[str] = Field(
        default_factory=list,
        description="Usually none: the pictures and their notes say it. At most one short line.",
    )
    note: str | None = Field(
        default=None,
        description='A condition for the whole section, shown in orange at its top, e.g. "NOTE: '
        'only\nfor transfers whose operation type has an approver".',
    )
    screens: list[Screen] = Field(
        default_factory=list,
        description="Real Odoo screens of this requirement, top to bottom.",
    )
    horizontal: bool = Field(
        default=False,
        validation_alias=AliasChoices("horizontal", "side_by_side"),
        description="Put the screens next to each other, when that reads better (e.g. before / "
        "after).",
    )


class FlowStep(ToolModel):
    title: str = Field(description='A document or step, e.g. "Equipment Loan".')
    lines: list[str] = Field(
        default_factory=list, description="What happens there, one or two short lines."
    )


class AccessRule(ToolModel):
    role: str = Field(description='Who, e.g. "Site team".')
    can: list[str] = Field(default_factory=list, description='E.g. "Create and submit progress".')
    cannot: list[str] = Field(default_factory=list, description='E.g. "See purchase orders".')


class Asked(ToolModel):
    point: str = Field(description='One point of the request, in a few words: "wrong PIN blocks".')
    where: str = Field(
        description="What shows it: a screen's name, a section's title (several with commas), "
        '"tests",\n"access", "context", "flow", or "chat" for a question or something left out.'
    )


class SpecPlan(ToolModel):
    asked: list[Asked] = Field(
        default_factory=list,
        description="First of all, every point of the request: each rule, label, message, "
        "exception and\ncase it names, one by one. Only a check: it is not drawn.",
    )
    title: str = Field(
        description='The feature in a few words, e.g. "Delivery deadline on quotations".'
    )
    need: str = Field(description="One line: what the client needs.")
    context: list[str] = Field(
        default_factory=list,
        description="Business context, at most 3 short lines: why, and any unusual flow.",
    )
    flow: list[FlowStep] = Field(
        default_factory=list,
        description="The big picture, in order: only when several documents depend on each "
        "other and the\nscreens alone do not show it. Leave out for a simple change.",
    )
    version: str = Field(description='Odoo version for the screenshots, e.g. "19.0".')
    modules: list[str] = Field(
        default_factory=list, description='Modules the screens need, e.g. ["sale_management"].'
    )
    prototype: Prototype | None = optional(
        "New fields and models created for real on the local database just for the\n"
        'screenshots (removed right after), so "to be" screens show them in place.'
    )
    sections: list[Section] = Field(description="The parts of the spec, top to bottom.")
    links: list[Link] = Field(
        default_factory=list,
        description="Dashed red arrows between two screens (by screen name), carrying a rule.",
    )
    access: list[AccessRule] = Field(
        default_factory=list,
        description="Who can do what, as a small table at the end: only when the change brings "
        "new roles or\nlimits. Who may click one button goes in that button's note.",
    )
    tests: list[str] = Field(
        default_factory=list,
        description='Test cases, e.g. "Salesperson: confirms a quotation without the date -> '
        'blocked".',
    )


SpecBuildParams = SpecPlan
"""The spec_build tool's input: the plan itself (`Parameters<plan::SpecPlan>` in Rust)."""


@dataclass(slots=True)
class ShotData:
    """A screenshot ready to place: its file (inside the session), the PNG, its map and
    what its scenario could not show."""

    path: str
    png: bytes
    map: list[Element] = field(default_factory=list)
    problems: list[ShotProblem] = field(default_factory=list)


@dataclass(slots=True)
class Report:
    """What was built, and what could not be done as asked."""

    elements: int = 0
    warnings: list[str] = field(default_factory=list)
