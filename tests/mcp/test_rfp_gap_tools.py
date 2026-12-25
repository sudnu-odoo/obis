import asyncio
from pathlib import Path
from typing import Any

import pytest

from obis.mcp import rfp_gap
from obis.mcp.errors import ToolError
from obis.mcp.server import DiagramServer
from obis.spreadsheet import CellEdit, RfpGap, Workbook, edit_cells, version_of

FILE = "outputs/RFP & GAP.xlsx"
ITEM = {"group": "Sales", "title": "Approve discounts", "min_days": 1, "max_days": 2}


@pytest.fixture
def no_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    async def calculate(_: bytes) -> list[CellEdit]:
        raise ToolError("No browser.")

    monkeypatch.setattr(rfp_gap, "calculate", calculate)


def call(folder: Path, tool: str, **arguments: Any) -> tuple[bool, str]:
    result = asyncio.run(DiagramServer(folder).call(tool, arguments))
    return bool(result.is_error), result.content[0].text  # type: ignore[union-attr]


def test_the_first_change_makes_the_sheet(tmp_path: Path, no_browser: None) -> None:
    failed, answer = call(tmp_path, "rfp_gap_write", rfp=[ITEM])
    assert not failed
    assert "SAL-01 Approve discounts" in answer
    assert "calculated when the person opens" in answer
    assert "SAL-01 | Approve discounts" in call(tmp_path, "rfp_gap_read")[1]


def test_a_refused_first_change_leaves_no_file(tmp_path: Path, no_browser: None) -> None:
    failed, answer = call(tmp_path, "rfp_gap_write", rfp=[{**ITEM, "group": "Nope"}])
    assert failed and "Use one of" in answer
    assert not (tmp_path / FILE).exists()


def test_results_are_saved_and_told(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def calculate(_: bytes) -> list[CellEdit]:
        return [CellEdit(sheet="RFP", cell="A5", value="SAL-01")]

    monkeypatch.setattr(rfp_gap, "calculate", calculate)
    _, answer = call(tmp_path, "rfp_gap_write", rfp=[ITEM])
    assert "Calculated by the sheet" in answer
    assert Workbook((tmp_path / FILE).read_bytes()).value("RFP", "A5") == "SAL-01"


def test_what_the_person_types_meanwhile_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / FILE
    typed = [CellEdit(sheet="Project Info", cell="B5", value="Nordwind")]

    async def calculate(_: bytes) -> list[CellEdit]:
        while typed:
            assert edit_cells(path, version_of(path), [typed.pop()], [])
        return []

    monkeypatch.setattr(rfp_gap, "calculate", calculate)
    call(tmp_path, "rfp_gap_write", rfp=[ITEM])
    sheet = RfpGap(Workbook(path.read_bytes()))
    assert sheet.project()["company"] == "Nordwind"
    assert [ref for ref, _ in sheet.items()] == ["SAL-01"]


def test_lines_can_be_read_in_full(tmp_path: Path, no_browser: None) -> None:
    call(tmp_path, "rfp_gap_write", rfp=[{**ITEM, "need": "As a manager, I approve."}])
    assert "As a manager, I approve." in call(tmp_path, "rfp_gap_read", refs=["SAL-01"])[1]
    assert call(tmp_path, "rfp_gap_read", refs=["SAL-09"]) == (True, "There is no line SAL-09.")


def test_reading_before_there_is_a_sheet(tmp_path: Path) -> None:
    assert call(tmp_path, "rfp_gap_read")[0]
