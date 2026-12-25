"""The assistant's view of the session's RFP & GAP spreadsheet."""

import asyncio
from collections.abc import Iterable, Mapping
from pathlib import Path

from obis.core.project_context.overview import OUTPUTS
from obis.spreadsheet import (
    FILE_NAME,
    CellValue,
    RfpGap,
    RfpGapChange,
    SpreadsheetError,
    Workbook,
    replace,
    version_of,
)

from .calculation import calculate
from .errors import ToolError

_ATTEMPTS = 3
"""The person may type in the sheet while it is being filled in: then it is read again."""
_NOT_CALCULATED = "The totals are calculated when the person opens the sheet."


async def write(session_dir: Path, change: RfpGapChange) -> str:
    """Apply `change` to the session's sheet, made first when there is none."""
    path = _path(session_dir)
    if not path.is_file():
        # Checked on an empty sheet: a refused first change leaves no file behind.
        await asyncio.to_thread(RfpGap(RfpGap.template()).apply, change)
        await asyncio.to_thread(RfpGap.create, path)
    for _ in range(_ATTEMPTS):
        version = version_of(path)
        workbook = Workbook(await asyncio.to_thread(path.read_bytes))
        sheet = RfpGap(workbook)
        await asyncio.to_thread(sheet.apply, change)
        is_calculated = await _calculate(workbook)
        if await asyncio.to_thread(replace, path, version, workbook):
            return "\n".join(
                [
                    f"Saved in {path.relative_to(session_dir)}.",
                    _lines_told(sheet),
                    *(_results(sheet) if is_calculated else [_NOT_CALCULATED]),
                ]
            )
    raise ToolError("The person is typing in the sheet. Nothing was saved: try again.")


def read(session_dir: Path, refs: list[str]) -> str:
    """The sheet in short, or the lines `refs` in full."""
    path = _path(session_dir)
    if not path.is_file():
        raise ToolError("This session has no RFP & GAP sheet yet: rfp_gap_write makes it.")
    sheet = RfpGap(Workbook(path.read_bytes()))
    if refs:
        return _in_full(sheet, refs)
    return "\n".join(
        [
            _fields("Project", sheet.project()),
            _fields("Settings", sheet.settings()),
            f"Groups: {', '.join(sheet.groups)}",
            *(["RFP:"] + [_item(ref, row) for ref, row in sheet.items()]),
            *(["GAP:"] + [_gap_line(line_id, row) for line_id, row in sheet.gap_lines()]),
            *_results(sheet),
        ]
    )


def _path(session_dir: Path) -> Path:
    return session_dir / OUTPUTS / FILE_NAME


async def _calculate(workbook: Workbook) -> bool:
    """Fill in what the formulas give now; False when this computer has no browser."""
    try:
        results = await calculate(await asyncio.to_thread(workbook.to_bytes))
    except ToolError:
        return False
    workbook.store_results(results)
    return True


def _lines_told(sheet: RfpGap) -> str:
    items = [f"{ref} {row.get('title')}" for ref, row in sheet.items()]
    lines = [f"{line_id} {row.get('title')}" for line_id, row in sheet.gap_lines()]
    return f"RFP items: {'; '.join(items) or 'none'}\nGAP lines: {'; '.join(lines) or 'none'}"


def _results(sheet: RfpGap) -> list[str]:
    problems = sheet.problems()
    return [
        "Calculated by the sheet: " + "; ".join(sheet.key_numbers()),
        "Its open checks: " + ("; ".join(problems) if problems else "none"),
    ]


def _in_full(sheet: RfpGap, refs: Iterable[str]) -> str:
    lines = dict(sheet.items()) | dict(sheet.gap_lines())
    missing = [ref for ref in refs if ref not in lines]
    if missing:
        raise SpreadsheetError(f"There is no line {', '.join(missing)}.")
    return "\n\n".join(_fields(ref, lines[ref]) for ref in refs)


def _item(ref: str, row: Mapping[str, CellValue]) -> str:
    days = f"{_shown(row.get('min_days'))}-{_shown(row.get('max_days'))} days"
    return " | ".join([ref, *(_shown(row.get(f)) for f in ("title", "type", "priority")), days])


def _gap_line(line_id: str, row: Mapping[str, CellValue]) -> str:
    days = f"BA {_shown(row.get('ba_days'))} + DEV {_shown(row.get('dev_days'))} days"
    shown = (_shown(row.get(f)) for f in ("title", "type", "priority", "phase", "validated"))
    return " | ".join([line_id, *shown, days])


def _fields(title: str, fields: Mapping[str, CellValue]) -> str:
    told = [f"{name}: {_shown(value)}" for name, value in fields.items()]
    return f"{title}: " + ("; ".join(told) or "empty")


def _shown(value: CellValue) -> str:
    if value is None:
        return "?"
    return f"{value:g}" if isinstance(value, float) else str(value)
