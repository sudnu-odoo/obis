"""Spreadsheets (.xlsx) kept exactly as their authors made them: only the cells that
change are rewritten, so colours, formulas, charts and lists stay untouched."""

from .rfp_gap import FILE_NAME, RfpGap, RfpGapChange
from .workbook import (
    CellEdit,
    CellValue,
    SpreadsheetError,
    Workbook,
    edit_cells,
    replace,
    version_of,
)

__all__ = [
    "FILE_NAME",
    "CellEdit",
    "CellValue",
    "RfpGap",
    "RfpGapChange",
    "SpreadsheetError",
    "Workbook",
    "edit_cells",
    "replace",
    "version_of",
]
