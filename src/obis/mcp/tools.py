"""The inputs of the diagram tools, with the descriptions the assistant reads."""

from typing import Literal

from pydantic import Field

from .schema import U32, ToolModel, optional

_COLOR = "One of: gray, blue, green, yellow, red, purple."


class Empty(ToolModel):
    pass


class AddBox(ToolModel):
    label: str = Field(description="Text shown in the box. Use \\n for line breaks.")
    x: float | None = optional(
        "Left position. Leave out x and y to place the box below the existing content."
    )
    y: float | None = optional("Top position.")
    width: float | None = optional("Width in pixels. Leave out to fit the label.")
    height: float | None = optional("Height in pixels. Leave out to fit the label.")
    color: str | None = optional(_COLOR)
    frame_id: str | None = optional("Id of the frame (screen) this box belongs to.")


class AddText(ToolModel):
    text: str
    image_id: str | None = optional(
        "Screenshot to write on (e.g. a new field's label where it will appear). With it,\n"
        "x and y are pixels of that PNG file; without it, canvas coordinates."
    )
    anchor: str | None = optional(
        "With image_id: something on the screenshot to place the text by, as listed by\n"
        'odoo_screenshots (e.g. "label:validity_date"), instead of x and y.'
    )
    place: str | None = optional(
        'Where the text goes relative to the anchor: "below" (default), "right" or "above".'
    )
    x: float | None = optional()
    y: float | None = optional()
    font_size: float | None = optional("Default 20. Use 28-36 for titles.")
    color: str | None = optional(
        "One of: gray, blue, green, yellow, red, purple. Use red for annotations\n"
        "(what is new or changes); leave out for normal text."
    )


class AddPointer(ToolModel):
    from_id: str = Field(description="Id of the note (usually a red text) the arrow starts from.")
    image_id: str | None = optional(
        "Screenshot the arrow points into. With it, x and y are pixels of that PNG file\n"
        "(as you see the image when you open it); without it, canvas coordinates."
    )
    anchor: str | None = optional(
        "With image_id: what to point at, as listed by odoo_screenshots (e.g.\n"
        '"validity_date", "button:action_confirm", "Expiration"), instead of x and y.'
    )
    x: float | None = optional()
    y: float | None = optional()
    color: str | None = optional("Default red.")


class AddHighlight(ToolModel):
    image_id: str | None = optional(
        "Screenshot the outline is drawn on. With it, x, y, width and height are pixels\n"
        "of that PNG file; without it, canvas coordinates."
    )
    anchor: str | None = optional(
        "With image_id: what to outline, as listed by odoo_screenshots (e.g.\n"
        '"validity_date", "row:validity_date" for the field with its label), instead of\n'
        "x, y, width and height."
    )
    x: float | None = optional("Left of the outlined area.")
    y: float | None = optional("Top of the outlined area.")
    width: float | None = optional()
    height: float | None = optional()
    color: str | None = optional("Default red.")


class AddArrow(ToolModel):
    from_id: str = Field(description="Id of the element the arrow starts from.")
    to_id: str = Field(description="Id of the element the arrow points to.")
    label: str | None = optional('Short text on the arrow, e.g. "creates".')


class AddFrame(ToolModel):
    name: str = Field(description='Name shown above the frame, e.g. "Sales order form".')
    x: float | None = optional()
    y: float | None = optional()
    width: float
    height: float


class AddImage(ToolModel):
    path: str = Field(
        description='PNG file inside the session folder, e.g. "screenshots/sale_order.png".'
    )
    x: float | None = optional()
    y: float | None = optional()
    width: float | None = optional("Display width; the height follows the image proportions.")


class SetText(ToolModel):
    id: str = Field(description="Id of a text, box, arrow or frame.")
    text: str


class MoveElement(ToolModel):
    id: str
    x: float
    y: float


class DeleteElements(ToolModel):
    ids: list[str]


class OdooModel(ToolModel):
    model: str = Field(description='Technical model name, e.g. "stock.picking".')
    fields: list[str] = Field(
        default=[],
        description="Fields to describe fully (type, relation, label, computed, choices, module).",
    )
    version: str | None = Field(
        default=None, description="Odoo version; the session's version when left out."
    )


class CodeSearch(ToolModel):
    words: str = Field(
        description="3 to 8 words as the code names them, or an exact name such as "
        '"stock.picking.button_validate" to get every module\'s part of it.'
    )
    modules: list[str] = Field(
        default=[], description="Technical module names, when you know them; else all are searched."
    )


class LookUp(ToolModel):
    depth: Literal["balanced", "deeper"] = Field(
        description="How far this message needs checking, by the session's mode."
    )
    reason: str = Field(
        description="Why this depth, for the person: at most 8 plain words in their language, "
        'e.g. "Changes stock value and accounting".'
    )
    screen_words: str = Field(
        default="",
        description="4 to 10 words Odoo may show on screen for it, synonyms included: a deposit "
        'is also "down payment", "prepayment", "online payment".',
    )
    code: list[CodeSearch] = Field(
        default=[], description="Everything to confirm in the code, 2 to 6 searches at once."
    )
    uses: list[str] = Field(
        default=[],
        description="Fields or methods whose every use matters, when a value changes: at most 3 "
        'bare names, e.g. ["date_done"]. Gives each line, in every module, that has it.',
    )
    versions: list[str] = Field(
        default=[], description="Odoo versions; the session's when left out. Two for a comparison."
    )


class CompareVersions(ToolModel):
    from_version: str = Field(description='The older Odoo version, e.g. "16.0".')
    to_version: str = Field(description='The newer Odoo version, e.g. "20.0".')
    modules: list[str] = Field(
        default=[],
        description="Technical names of the app's main modules, at most 4, e.g. "
        '["sale", "sale_management"]: what each adds, with its menus and settings.',
    )
    models: list[str] = Field(
        default=[],
        description='Technical model names, e.g. ["sale.order"]; without modules, across all.',
    )


class WhereUsed(ToolModel):
    name: str = Field(
        description='A field or method name, e.g. "scheduled_date" or "button_validate".'
    )
    model: str | None = Field(
        default=None,
        description="The model it belongs to, to list the modules defining or overriding it.",
    )
    version: str | None = Field(
        default=None, description="Odoo version; the session's version when left out."
    )


class PageShot(ToolModel):
    page: str = Field(
        description='Path on the local Odoo, e.g. "/odoo/sales/3" or '
        '"/report/html/sale.report_saleorder/3".'
    )
    name: str = Field(description='Short file name for the screenshot, e.g. "quotation_form".')
    width: U32 | None = optional("Browser width in pixels (default 1440).")
    height: U32 | None = optional("Browser height in pixels (default 900).")


class Screenshots(ToolModel):
    version: str = Field(
        description='Odoo version, e.g. "19.0". When the session already has a database (the '
        "user's\nchoice, or the one its first screenshots used), that database's version is used."
    )
    modules: list[str] = Field(
        description='Technical names of the modules the pages need, e.g. ["sale_management", '
        '"stock"];\nmissing ones are installed.'
    )
    pages: list[PageShot] = Field(description="Every page you need, taken in one go.")


class OdooViews(ToolModel):
    models: list[str] = Field(
        description='Models whose screens you will show or point at, e.g. ["purchase.order", '
        '"account.move"].'
    )
    version: str | None = optional('Odoo version, e.g. "19.0" (the session\'s when left out).')
    modules: list[str] = Field(
        default=[],
        description='Modules the models need, e.g. ["purchase"]; missing ones are installed.',
    )


class ReadRfpGap(ToolModel):
    refs: list[str] = Field(
        default_factory=list,
        description="Refs or GAP IDs to read in full, e.g. SAL-02 or SAL-02.1.",
    )


SUMMARY = (
    "List the elements of the diagram (ids, kinds, texts, positions, sizes). Call this before "
    "changing existing elements."
)
ADD_BOX = "Add a box with a label, e.g. a model, a screen part or a step. Returns its id."
ADD_TEXT = (
    "Add free text such as a title, a short explanation or a red annotation note. Returns its id."
)
ADD_POINTER = (
    "Draw an annotation arrow from a note to a spot, e.g. the field on a screenshot the note "
    "talks about. Give image_id to use the screenshot's own pixel coordinates. Returns its id."
)
ADD_HIGHLIGHT = (
    "Outline (no fill) part of a screenshot or of the canvas, to mark what is new, hidden or "
    "changed. Give image_id to use the screenshot's own pixel coordinates. Returns its id."
)
ADD_ARROW = "Connect two elements with an arrow, optionally labelled. Returns its id."
ADD_FRAME = "Add a named frame grouping one screen or one part of the spec. Returns its id."
ADD_IMAGE = (
    "Place a PNG from the session folder (e.g. a screenshot) on the diagram. Returns its id."
)
SET_TEXT = "Change the text of a text, box label, arrow label or frame name."
MOVE = "Move an element (its label, frame content and arrows follow)."
DELETE = "Delete elements, with their labels and attached arrows."
SCREENSHOTS = (
    "Take screenshots of pages of a fresh local Odoo database (no customer data), logged in as "
    "admin, all in one go: ask for every page you need in one call. They are saved in the "
    "session's screenshots folder. The answer lists, per screenshot, what is on it (fields, "
    "labels, buttons, columns, tabs; texts on reports) with names you can use as `anchor` in "
    "diagram_add_highlight, diagram_add_pointer and diagram_add_text. The first call for a "
    "version and module set creates the database, which can take several minutes. Place each "
    "image with diagram_add_image."
)
VIEWS = (
    "What the screens of each model really hold on the local Odoo, read from Odoo's own views "
    "in seconds: every field, button, tab and list column, by its anchor and label. What a tab "
    'holds is indented under it; "optional" is a column shown only when the user adds it; '
    '"only with" lists what a setting or an access right shows. Call it once, with the models '
    "whose existing screens the spec shows, before writing notes and links: point only at what "
    "it lists, never at a name from memory."
)
MODEL = (
    "Everything Odoo has on a model, in one step, from the whole source of the session's "
    "version (all modules, Community and Enterprise): the fields each module adds, the "
    "statuses, the buttons of its views, and the methods several modules override. Give "
    "`fields` to get their full details. Use it instead of searching the source for a model's "
    "fields and buttons."
)
WHERE_USED = (
    "Where a field or method name is used across all modules of the session's version: the "
    "modules defining or overriding it (give `model`), and the code and views using it. Use it "
    "to find what else a change touches (impact, edge cases), instead of searching the source."
)
LOOK_UP = (
    "Start here for any question on how Odoo works. One call gives the real names on the screens "
    "(settings and menus with their path; fields and buttons with their tab and section on the "
    "form, when they are hidden or locked, and who sees them), the code behind them, and what the "
    "session's database already has of its own: Studio fields, automations and custom modules. "
    "It covers every module except the country packages (l10n_*). Put everything you need in this "
    "one call; call it again only for a point you still want to state and did not see."
)
COMPARE = (
    "What differs between two Odoo versions, read from the source of both: the menus, settings, "
    "buttons and tabs only one of them has, the models a module "
    "gained or lost, and the fields, types, labels, choices and buttons that differ on a model. "
    "Give `modules` for an app, `models` for details, or both. Something listed as gone may "
    "have been renamed or moved: check before saying it was removed."
)
SPEC_BUILD = (
    "Build the whole spec diagram from one plan: title, need, business context, numbered "
    "sections with real Odoo screens, short notes pointing at what they are about, new fields "
    "and screens shown as they will look, and test cases. Every screenshot is taken in one go "
    "and everything is laid out for you, so nothing overlaps. Calling it again replaces what "
    "it built before (hand-made elements stay): to "
    "correct or change the spec, use spec_change. Anchors are names on the screen such as "
    '"validity_date", "button:action_confirm", "row:validity_date", "column:product_id" or a '
    "visible text."
)
SPEC_CHANGE = (
    "Correct the plan spec_build got last, also one it refused or one from an earlier message, "
    "and build it again: send only what changes. Screens that stay the same are not taken "
    "again, so a change of text is quick. Put every correction in one call."
)
RFP_GAP_WRITE = (
    "Fill in the team's RFP & GAP spreadsheet of this session: project info, estimate settings, "
    "RFP items and GAP lines. The first call makes the file from the team's template; the person "
    "sees it in the side panel and can type in it too. The template calculates Refs, totals, "
    "team size and budgets: never work them out yourself. Put many lines in one call. A wrong "
    "line is refused with the reason, and then nothing of that call is saved. The answer lists "
    "the Refs, the days calculated and the checks still open."
)
RFP_GAP_READ = (
    "Read the session's RFP & GAP spreadsheet as it is now, with what the person typed: project "
    "info, settings, every RFP item and GAP line in short, the days calculated and the checks "
    "still open. Give `refs` to get the full text of some lines. Use it before changing a sheet "
    "you did not write in this message."
)
