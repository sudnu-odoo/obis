"""The team's RFP & GAP workbook: filling its input cells, reading them back.

The template does the calculations; this module only knows where its inputs are.
Columns and settings are found by their label, so a template with an extra column or
row keeps working.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from obis.core.fsutil import write_atomic

from .workbook import CellValue, SpreadsheetError, Workbook

FILE_NAME = "RFP & GAP.xlsx"
_TEMPLATE = resources.files("obis.spreadsheet") / "rfp_gap_template.xlsx"

NEW_SCOPE = "NEW"
"""A GAP line for something that was not in the RFP."""
_REF_JOIN = " · "
_TITLE_IN_REF = 45
"""How much of an item's title the template shows after its Ref."""
_HEADER_ROW = 4
_FIRST_ROW = 5
_LAST_ROWS = {"RFP": 304, "GAP": 504}
_DAY_ZERO = date(1899, 12, 30).toordinal()


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RfpItem(_Input):
    """One requirement. With `ref` it changes that item (only the fields given); without,
    it is added at the end."""

    ref: str | None = Field(
        None, description="Ref of an existing item to change, e.g. SAL-02. Leave out to add one."
    )
    group: str | None = Field(None, description="One of the workbook's groups, e.g. Sales.")
    title: str | None = None
    need: str | None = Field(
        None, description="The need as a user story: As a <role>, I want <what>, so that <why>."
    )
    acceptance: str | None = Field(
        None, description="Acceptance criteria: how the client sees that it works."
    )
    type: str | None = Field(
        None,
        description="Standard, Studio, Custom, Integration, Data Migration, To Validate, "
        "Not Possible or Need More Info.",
    )
    priority: str | None = Field(
        None, description="Must or Should (in budget), Nice or Future (optional), Drop."
    )
    min_days: float | None = Field(None, ge=0)
    max_days: float | None = Field(None, ge=0)
    solution: str | None = Field(None, description="How Odoo covers it, for the client to read.")


class GapLine(_Input):
    """One line of the GAP analysis. With `id` it changes that line; without, it is added."""

    id: str | None = Field(None, description="GAP ID of an existing line to change: SAL-02.1.")
    rfp_ref: str | None = Field(
        None, description="Ref of the RFP item it details, or NEW for scope not in the RFP."
    )
    group: str | None = Field(None, description="Leave out to take the RFP item's group.")
    title: str | None = None
    need: str | None = Field(None, description="AS-IS: how the client works today.")
    solution: str | None = Field(None, description="TO-BE: how it will work in Odoo.")
    type: str | None = None
    priority: str | None = None
    phase: str | None = Field(None, description="Phase 1 to Phase 5.")
    ba_days: float | None = Field(None, ge=0, description="Analysis, configuration, test support.")
    dev_days: float | None = Field(None, ge=0, description="Development only.")
    lines_of_code: float | None = Field(None, ge=0, description="Custom lines only.")
    validated: str | None = Field(None, description="Yes, No or TBD: agreed by the client.")
    key_user: str | None = Field(None, description="Role or department, never a person's name.")
    technical_notes: str | None = None


class KeyUser(_Input):
    area: str = Field(description="Odoo app or area.")
    key_user: str | None = Field(None, description="The role, never a person's name.")
    pain_points: str | None = None


class ProjectInfo(_Input):
    company: str | None = None
    entities: str | None = Field(None, description="Group, entities and countries.")
    overview: str | None = Field(None, description="What the company does.")
    employees: str | None = None
    odoo_users: int | None = Field(None, ge=0)
    current_systems: str | None = None
    odoo: str | None = Field(None, description="Odoo version, edition and hosting.")
    gap_start: date | None = None
    decision_by: date | None = None
    implementation_start: date | None = None
    go_live: date | None = None
    products: str | None = None
    transactions: str | None = Field(None, description="Transactions per month.")
    history: str | None = Field(None, description="Historical data to migrate.")
    objectives: str | None = None
    key_users: list[KeyUser] | None = Field(None, description="Replaces the whole list.")


class Settings(_Input):
    """What the estimate is calculated with. Prices and day rates are the team's to set."""

    risk: str | None = Field(None, description="Low, Medium or High: contingency on the RFP.")
    days_per_week: float | None = Field(None, gt=0, description="Consultant days per week.")
    full_users: int | None = Field(None, ge=0)
    light_users: int | None = Field(None, ge=0)
    trips: int | None = Field(None, ge=0, description="On-site trips.")
    consultants_per_trip: int | None = Field(None, ge=0)
    assumptions: list[str] | None = Field(
        None, description="Assumptions and exclusions; replaces the whole list (10 at most)."
    )


class RfpGapChange(_Input):
    project: ProjectInfo | None = None
    settings: Settings | None = None
    rfp: list[RfpItem] = Field(default_factory=list)
    gap: list[GapLine] = Field(default_factory=list)
    remove: list[str] = Field(
        default_factory=list,
        description="Refs or GAP IDs written by mistake. For something the client gave up, "
        "set priority Drop instead: it stays on record.",
    )


_RFP_COLUMNS = {
    "group": "Group",
    "title": "Title",
    "need": "Need",
    "acceptance": "Acceptance",
    "type": "Type",
    "priority": "Priority",
    "min_days": "Min days",
    "max_days": "Max days",
    "solution": "Solution",
}
_GAP_COLUMNS = {
    "rfp_ref": "RFP Ref",
    "group": "Group",
    "title": "Title",
    "need": "Need",
    "solution": "Solution",
    "type": "Type",
    "priority": "Priority",
    "phase": "Phase",
    "ba_days": "BA days",
    "dev_days": "DEV days",
    "lines_of_code": "LoC",
    "validated": "Validated",
    "key_user": "Key user",
    "technical_notes": "Technical notes",
}
_GAP_DATES = (
    "AS-IS done",
    "Analysis & Design done",
    "TO-BE done",
    "Dev Ana done",
    "(not used)",
    "PD approved",
)
"""Filled by the team as the analysis goes; they move with their line."""
_PROJECT_LABELS = {
    "company": "Company name",
    "entities": "Group / entities",
    "overview": "Business overview",
    "employees": "Employees",
    "odoo_users": "Expected Odoo users",
    "current_systems": "Current systems",
    "odoo": "Odoo version",
    "gap_start": "Target GAP start",
    "decision_by": "Decision by",
    "implementation_start": "Implementation start",
    "go_live": "First go-live",
    "products": "Products",
    "transactions": "Transactions",
    "history": "Historical data",
}
_SETTING_LABELS = {
    "risk": "Risk level",
    "days_per_week": "Team capacity",
    "full_users": "Odoo licenses - full users",
    "light_users": "Odoo licenses - light users",
    "trips": "On-site trips",
    "consultants_per_trip": "Consultants per trip",
}

type _Row = dict[str, CellValue]


@dataclass(frozen=True, slots=True)
class _Table:
    """A sheet's list of lines: where each field is."""

    sheet: str
    id_column: str
    columns: dict[str, str]
    """The column letter of each field the sheet has."""

    @property
    def rows(self) -> range:
        return range(_FIRST_ROW, _LAST_ROWS[self.sheet] + 1)


class RfpGap:
    """The workbook's inputs, in the words of the team."""

    def __init__(self, workbook: Workbook) -> None:
        if not {"RFP", "GAP", "Project Info", "RFP Budget", "Lists"} <= set(workbook.sheet_names):
            raise SpreadsheetError("This spreadsheet is not the team's RFP & GAP template.")
        self._book = workbook
        self._rfp_table = self._table("RFP", "Ref", _RFP_COLUMNS)
        dates = {label: label for label in _GAP_DATES}
        self._gap_table = self._table("GAP", "GAP ID", _GAP_COLUMNS | dates)
        self._codes = {
            str(name): str(self._book.value("Lists", f"B{row}") or "OTH")
            for row in range(2, 42)
            if (name := self._book.value("Lists", f"A{row}"))
        }

    @staticmethod
    def create(path: Path) -> None:
        """Put an empty copy of the team's template at `path`."""
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, _TEMPLATE.read_bytes())

    @staticmethod
    def template() -> Workbook:
        return Workbook(_TEMPLATE.read_bytes())

    @property
    def groups(self) -> list[str]:
        return list(self._codes)

    def apply(self, change: RfpGapChange) -> None:
        """Write a change. It is checked first: a wrong line changes nothing."""
        rfp, gap = self._changed_lines(change)
        if change.project:
            self._write_project(change.project)
        if change.settings:
            self._write_settings(change.settings)
        self._store(self._rfp_table, rfp)
        self._store(self._gap_table, gap)

    def items(self) -> list[tuple[str, _Row]]:
        """The RFP's lines with their Ref."""
        rows = self._read(self._rfp_table)
        return list(zip(self._refs(rows), rows, strict=True))

    def gap_lines(self) -> list[tuple[str, _Row]]:
        """The GAP's lines with their ID."""
        rows = self._read(self._gap_table)
        return list(zip(_gap_ids(rows), rows, strict=True))

    def project(self) -> dict[str, CellValue]:
        return self._labelled("Project Info", _PROJECT_LABELS)

    def settings(self) -> dict[str, CellValue]:
        return self._labelled("RFP Budget", _SETTING_LABELS)

    def key_numbers(self) -> list[str]:
        """The days the workbook calculated, as its Start sheet tells them. Amounts are
        left out: they rest on the team's own rates."""
        told = []
        for row in self._between("KEY NUMBERS", "DATA CHECKS"):
            label, value, detail = self._start_row(row)
            if isinstance(value, float) and "IDR" not in label:
                detail = "" if "IDR" in detail else detail
                told.append(f"{label}: {_shown(label, value)}" + (f" ({detail})" if detail else ""))
        return told

    def problems(self) -> list[str]:
        """The workbook's own data checks that are not met."""
        told = []
        for row in self._between("DATA CHECKS", None):
            status = self._book.value("Start", f"E{row}")
            if status in ("Fix", "Fill", "Review"):
                label, value, _ = self._start_row(row)
                shown = f" ({_shown(label, value)})" if isinstance(value, float) and value else ""
                told.append(f"{status}: {label}{shown}")
        return told

    # Lines

    def _changed_lines(self, change: RfpGapChange) -> tuple[list[_Row], list[_Row]]:
        rfp = self.items()
        gap = self.gap_lines()
        old_refs = [ref for ref, _ in rfp]
        by_ref = dict(rfp)
        by_id = dict(gap)
        self._check_removals(change.remove, by_ref, by_id)
        kept = [row for ref, row in rfp if ref not in change.remove]
        for item in change.rfp:
            row = self._merge(item, "ref", by_ref, kept, required=("group", "title"))
            low, high = row.get("min_days"), row.get("max_days")
            if isinstance(low, (int, float)) and isinstance(high, (int, float)) and low > high:
                raise SpreadsheetError(f"{row['title']}: the minimum is above the maximum.")
        # Refs number the items of a group in order: they can move when lines change.
        new_refs = self._refs(kept)
        position = {id(row): i for i, row in enumerate(kept)}
        items = {old: position.get(id(row)) for old, (_, row) in zip(old_refs, rfp, strict=True)}
        lines = [row for line_id, row in gap if line_id not in change.remove]
        for row in lines:
            self._follow(row, items, kept, new_refs)
        for line in change.gap:
            self._write_gap_line(line, by_id, lines, dict(zip(new_refs, kept, strict=True)))
        for table, rows in ((self._rfp_table, kept), (self._gap_table, lines)):
            if len(rows) > len(table.rows):
                raise SpreadsheetError(f"The {table.sheet} sheet holds {len(table.rows)} lines.")
        return kept, lines

    def _check_removals(
        self, remove: Sequence[str], items: dict[str, _Row], lines: dict[str, _Row]
    ) -> None:
        for ref in remove:
            if ref not in items and ref not in lines:
                raise SpreadsheetError(f"There is no line {ref}.")
            if ref in items and self._refs_are_final():
                raise SpreadsheetError(
                    f"The Refs are final since the deal closed. Set {ref} to Drop instead."
                )

    def _merge(
        self,
        given: RfpItem | GapLine,
        key: str,
        existing: dict[str, _Row],
        rows: list[_Row],
        required: tuple[str, ...],
    ) -> _Row:
        """Change the line `given` names, or add it to `rows`."""
        fields = given.model_dump(exclude_none=True)
        name = fields.pop(key, None)
        if name is None:
            row: _Row = {}
            rows.append(row)
        elif name in existing and any(r is existing[name] for r in rows):
            row = existing[name]
        else:
            raise SpreadsheetError(f"There is no line {name}.")
        for field, value in fields.items():
            row[field] = self._listed(field, value)
        for field in required:
            if not row.get(field):
                label = row.get("title") or name or "A new line"
                raise SpreadsheetError(f"{label}: give its {field.replace('_', ' ')}.")
        return row

    def _write_gap_line(
        self, line: GapLine, by_id: dict[str, _Row], lines: list[_Row], items: dict[str, _Row]
    ) -> None:
        ref = line.rfp_ref and line.rfp_ref.split(_REF_JOIN)[0].strip()
        if ref and ref != NEW_SCOPE:
            if ref not in items:
                raise SpreadsheetError(f"There is no RFP item {ref}. Use its Ref, or NEW.")
            item = items[ref]
            inherited = {
                field: str(item[field])
                for field in ("group", "title", "type", "priority")
                if line.id is None and getattr(line, field) is None and item.get(field)
            }
            line = line.model_copy(update={"rfp_ref": _ref_label(ref, item), **inherited})
        self._merge(line, "id", by_id, lines, required=("rfp_ref", "group", "title"))

    def _follow(
        self, row: _Row, items: dict[str, int | None], kept: list[_Row], refs: list[str]
    ) -> None:
        """Keep a GAP line on the item it details when that item's Ref or title changed."""
        old = str(row.get("rfp_ref") or "").split(_REF_JOIN)[0]
        if old not in items:
            return
        at = items[old]
        if at is None:
            raise SpreadsheetError(f"{old} has GAP lines. Remove them first, or set it to Drop.")
        row["rfp_ref"] = _ref_label(refs[at], kept[at])

    def _refs(self, rows: list[_Row]) -> list[str]:
        """Each item's Ref, as the sheet's formula gives it, or as typed once final."""
        seen: dict[str, int] = {}
        refs = []
        for at, row in enumerate(rows):
            group = str(row.get("group") or "")
            seen[group] = seen.get(group, 0) + 1
            typed = self._book.value("RFP", f"A{_FIRST_ROW + at}") if self._refs_are_final() else ""
            made = f"{self._codes.get(group, 'OTH')}-{seen[group]:02d}" if group else ""
            refs.append(str(typed or made))
        return refs

    def _refs_are_final(self) -> bool:
        first = f"A{_FIRST_ROW}"
        return bool(self._book.value("RFP", first)) and not self._book.is_calculated("RFP", first)

    def _listed(self, field: str, value: CellValue) -> CellValue:
        """A value as the sheet's own list writes it; anything else would not count."""
        column = {"group": "A", "type": "D", "priority": "G", "phase": "M", "validated": "O"}
        if field not in column or not isinstance(value, str):
            return value
        choices = [
            str(choice)
            for row in range(2, 42)
            if (choice := self._book.value("Lists", f"{column[field]}{row}"))
        ]
        found = next((c for c in choices if c.lower() == value.strip().lower()), None)
        if found is None:
            raise SpreadsheetError(f"{value} is not a {field}. Use one of: {', '.join(choices)}.")
        return found

    # Cells

    def _table(self, sheet: str, id_label: str, labels: dict[str, str]) -> _Table:
        headers = {
            letter: str(self._book.value(sheet, f"{letter}{_HEADER_ROW}") or "")
            for letter in _letters(50)
        }

        def column(label: str) -> str | None:
            starts = (c for c, header in headers.items() if header.startswith(label))
            return next(starts, None)

        found = {field: at for field, label in labels.items() if (at := column(label))}
        return _Table(sheet, column(id_label) or "A", found)

    def _read(self, table: _Table) -> list[_Row]:
        """Every line up to the last filled one; an empty line in between is dropped."""
        rows = []
        for number in table.rows:
            row = {
                field: value
                for field, letter in table.columns.items()
                if (value := self._book.value(table.sheet, f"{letter}{number}")) is not None
            }
            if row:
                rows.append(row)
        return rows

    def _store(self, table: _Table, rows: list[_Row]) -> None:
        unknown = {field for row in rows for field in row} - set(table.columns)
        if unknown:
            raise SpreadsheetError(f"The {table.sheet} sheet has no column for {min(unknown)}.")
        for at, number in enumerate(table.rows):
            row = rows[at] if at < len(rows) else {}
            for field, letter in table.columns.items():
                self._put(table.sheet, f"{letter}{number}", row.get(field))

    def _write_project(self, project: ProjectInfo) -> None:
        fields = project.model_dump(exclude_none=True, exclude={"objectives", "key_users"})
        self._write_labelled("Project Info", _PROJECT_LABELS, fields)
        if project.objectives is not None:
            row = self._row_of("Project Info", "Objectives")
            self._put("Project Info", f"B{row}", project.objectives)
        if project.key_users is not None:
            start = self._row_of("Project Info", "Odoo app / area") + 1
            end = self._row_of("Project Info", "TERMINOLOGY") - 1
            people = [(p.area, p.key_user, p.pain_points) for p in project.key_users]
            self._write_list("Project Info", range(start, end), "ABC", people)

    def _write_settings(self, settings: Settings) -> None:
        fields = settings.model_dump(exclude_none=True, exclude={"assumptions"})
        if "risk" in fields:
            fields["risk"] = str(fields["risk"]).capitalize()
            if fields["risk"] not in ("Low", "Medium", "High"):
                raise SpreadsheetError("The risk is Low, Medium or High.")
        self._write_labelled("RFP Budget", _SETTING_LABELS, fields)
        if settings.assumptions is not None:
            start = self._row_of("RFP Budget", "ASSUMPTIONS") + 1
            lines = [(text,) for text in settings.assumptions]
            self._write_list("RFP Budget", range(start, start + 10), "B", lines)

    def _write_labelled(
        self, sheet: str, labels: dict[str, str], fields: dict[str, CellValue]
    ) -> None:
        for field, value in fields.items():
            self._put(sheet, f"B{self._row_of(sheet, labels[field])}", value)

    def _write_list(
        self, sheet: str, rows: range, columns: str, lines: Sequence[tuple[CellValue, ...]]
    ) -> None:
        if len(lines) > len(rows):
            raise SpreadsheetError(f"{sheet} has room for {len(rows)} lines here, not more.")
        for at, number in enumerate(rows):
            values = lines[at] if at < len(lines) else (None,) * len(columns)
            for letter, value in zip(columns, values, strict=True):
                self._put(sheet, f"{letter}{number}", value)

    def _put(self, sheet: str, cell: str, value: object) -> None:
        if isinstance(value, date):
            value = float(value.toordinal() - _DAY_ZERO)
        if isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        self._book.write(sheet, cell, value)  # type: ignore[arg-type]

    def _labelled(self, sheet: str, labels: dict[str, str]) -> dict[str, CellValue]:
        read = {}
        for field, label in labels.items():
            value = self._book.value(sheet, f"B{self._row_of(sheet, label)}")
            if value is not None:
                read[field] = value
        return read

    def _row_of(self, sheet: str, label: str) -> int:
        return self._first_row(sheet, "A", lambda text: text.startswith(label), label)

    def _between(self, start: str, end: str | None) -> Iterable[int]:
        """The rows of one part of the Start sheet, from the header after its title."""
        first = self._first_row("Start", "A", lambda text: start in text, start) + 2
        if end is None:
            return range(first, first + 40)
        return range(first, self._first_row("Start", "A", lambda text: end in text, end))

    def _first_row(self, sheet: str, column: str, wanted: Callable[[str], bool], label: str) -> int:
        for row in range(1, 150):
            text = self._book.value(sheet, f"{column}{row}")
            if isinstance(text, str) and wanted(text):
                return row
        raise SpreadsheetError(f"The {sheet} sheet has no {label} any more.")

    def _start_row(self, row: int) -> tuple[str, CellValue, str]:
        label, value, detail = (self._book.value("Start", f"{c}{row}") for c in "BCD")
        return str(label or ""), value, detail if isinstance(detail, str) else ""


def _shown(label: str, value: float) -> str:
    """A number of the Start sheet: a share when its label tells one."""
    is_share = any(word in label for word in ("done", "progress", "share"))
    return f"{value:.0%}" if is_share else f"{round(value, 1):g}"


def _ref_label(ref: str, item: _Row) -> str:
    """As the template's own list shows it, so that its dropdown knows the value."""
    return f"{ref}{_REF_JOIN}{str(item.get('title') or item.get('need') or '')[:_TITLE_IN_REF]}"


def _gap_ids(rows: list[_Row]) -> list[str]:
    seen: dict[str, int] = {}
    ids = []
    for row in rows:
        ref = str(row.get("rfp_ref") or "").split(" ")[0]
        seen[ref] = seen.get(ref, 0) + 1
        ids.append(f"{ref}.{seen[ref]}" if ref else f"TBD.{seen[ref]}")
    return ids


def _letters(count: int) -> list[str]:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return [(alphabet[i // 26 - 1] if i >= 26 else "") + alphabet[i % 26] for i in range(count)]
