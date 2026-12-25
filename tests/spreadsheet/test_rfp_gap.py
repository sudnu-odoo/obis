from typing import Any

import pytest

from obis.core.guides import GUIDES
from obis.spreadsheet import RfpGap, RfpGapChange, SpreadsheetError


def change(**parts: Any) -> RfpGapChange:
    return RfpGapChange.model_validate(parts)


def item(title: str, group: str = "Sales", **fields: Any) -> dict[str, Any]:
    return {"group": group, "title": title, **fields}


@pytest.fixture
def sheet() -> RfpGap:
    sheet = RfpGap(RfpGap.template())
    sheet.apply(
        change(
            rfp=[item("Approve discounts", type="custom", priority="must"), item("Print offers")]
        )
    )
    return sheet


def refs(sheet: RfpGap) -> list[str]:
    return [ref for ref, _ in sheet.items()]


def test_items_get_their_ref_from_their_group(sheet: RfpGap) -> None:
    sheet.apply(change(rfp=[item("Track leads", group="crm")]))
    assert refs(sheet) == ["SAL-01", "SAL-02", "CRM-01"]


def test_words_are_written_as_the_lists_have_them(sheet: RfpGap) -> None:
    first = sheet.items()[0][1]
    assert (first["type"], first["priority"]) == ("Custom", "Must")


def test_a_change_of_one_field_keeps_the_others(sheet: RfpGap) -> None:
    sheet.apply(change(rfp=[{"ref": "SAL-01", "max_days": 4}]))
    first = sheet.items()[0][1]
    assert (first["title"], first["max_days"]) == ("Approve discounts", 4)


def test_a_gap_line_takes_what_it_does_not_say_from_its_item(sheet: RfpGap) -> None:
    sheet.apply(change(gap=[{"rfp_ref": "SAL-01", "ba_days": 1, "dev_days": 2}]))
    line_id, line = sheet.gap_lines()[0]
    assert line_id == "SAL-01.1"
    assert line["rfp_ref"] == "SAL-01 · Approve discounts"
    assert (line["group"], line["type"]) == ("Sales", "Custom")


def test_gap_lines_follow_their_item_to_its_new_ref(sheet: RfpGap) -> None:
    sheet.apply(change(gap=[{"rfp_ref": "SAL-02"}]))
    sheet.apply(change(remove=["SAL-01"]))
    assert refs(sheet) == ["SAL-01"]
    assert sheet.gap_lines()[0][1]["rfp_ref"] == "SAL-01 · Print offers"


@pytest.mark.parametrize(
    ("wrong", "reason"),
    [
        ({"rfp": [item("x", group="Nope")]}, "Use one of"),
        ({"rfp": [{"ref": "SAL-09", "title": "x"}]}, "no line SAL-09"),
        ({"rfp": [item("x", min_days=3, max_days=1)]}, "above the maximum"),
        ({"rfp": [{"title": "x"}]}, "give its group"),
        ({"gap": [{"rfp_ref": "ZZZ-01"}]}, "no RFP item ZZZ-01"),
        ({"remove": ["ZZZ-01"]}, "no line ZZZ-01"),
        ({"settings": {"risk": "huge"}}, "Low, Medium or High"),
    ],
)
def test_a_wrong_line_changes_nothing(sheet: RfpGap, wrong: dict[str, Any], reason: str) -> None:
    before = sheet.items()
    with pytest.raises(SpreadsheetError, match=reason):
        sheet.apply(change(**wrong))
    assert sheet.items() == before


def test_an_item_with_gap_lines_is_not_removed(sheet: RfpGap) -> None:
    sheet.apply(change(gap=[{"rfp_ref": "SAL-01"}]))
    with pytest.raises(SpreadsheetError, match="has GAP lines"):
        sheet.apply(change(remove=["SAL-01"]))


def test_project_and_settings_are_found_by_their_label(sheet: RfpGap) -> None:
    sheet.apply(
        change(project={"company": "Nordwind", "go_live": "2027-03-01"}, settings={"risk": "high"})
    )
    assert sheet.project()["company"] == "Nordwind"
    assert sheet.project()["go_live"] == 46447
    assert sheet.settings()["risk"] == "High"


def test_the_guide_names_every_group(sheet: RfpGap) -> None:
    guide = dict(GUIDES)["rfp-gap.md"]
    assert f"exactly one of: {', '.join(sheet.groups)}." in guide
