import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from obis.spreadsheet import (
    CellEdit,
    RfpGap,
    SpreadsheetError,
    Workbook,
    edit_cells,
    replace,
    version_of,
)


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "sheet.xlsx"
    RfpGap.create(path)
    return path


def parts(contents: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(BytesIO(contents)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_a_change_touches_only_its_sheet_and_the_texts(file: Path) -> None:
    before = parts(file.read_bytes())
    book = Workbook(file.read_bytes())
    book.write("RFP", "C5", "Approve discounts")
    after = parts(book.to_bytes())
    changed = {name for name in before if before[name] != after[name]}
    assert before.keys() == after.keys()
    # "Calculate when opened" was in the template already.
    assert len(changed) == 2


@pytest.mark.parametrize("value", ["A & B <c>\nsecond line", 12.5, 3.0, True])
def test_a_typed_value_is_read_back(file: Path, value: str | float | bool) -> None:
    book = Workbook(file.read_bytes())
    book.write("RFP", "C5", value)
    assert Workbook(book.to_bytes()).value("RFP", "C5") == value


def test_an_emptied_cell_is_empty(file: Path) -> None:
    book = Workbook(file.read_bytes())
    book.write("RFP", "C5", "x")
    book.write("RFP", "C5", None)
    assert Workbook(book.to_bytes()).value("RFP", "C5") is None


def test_formulas_are_never_typed_over(file: Path) -> None:
    with pytest.raises(SpreadsheetError, match="is calculated"):
        Workbook(file.read_bytes()).write("RFP", "A5", "SAL-01")


def test_results_are_kept_with_their_formula(file: Path) -> None:
    book = Workbook(file.read_bytes())
    book.store_results([CellEdit(sheet="RFP", cell="A5", value="SAL-01")])
    saved = Workbook(book.to_bytes())
    assert saved.value("RFP", "A5") == "SAL-01"
    assert saved.is_calculated("RFP", "A5")


def test_an_edit_made_on_an_older_version_is_not_saved(file: Path) -> None:
    seen = version_of(file)
    edit = CellEdit(sheet="RFP", cell="C5", value="x")
    newer = edit_cells(file, seen, [edit], [])
    assert newer not in (None, seen)
    assert edit_cells(file, seen, [edit], []) is None
    assert not replace(file, seen, Workbook(file.read_bytes()))


def test_another_kind_of_file_is_refused() -> None:
    with pytest.raises(SpreadsheetError, match="not a spreadsheet"):
        Workbook(b"text")
