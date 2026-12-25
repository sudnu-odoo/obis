"""What the tool puts right by itself, so that the first build of a plan succeeds and its
pictures agree with their notes."""

from typing import Any

import pytest
from plan_helpers import base, el, plan, png

from obis.excalidraw import Rect
from obis.mcp import anchors
from obis.mcp.plan import (
    ShotData,
    SpecPlan,
    auto_prototype,
    crossing_arrows,
    heal,
    hide_absent_buttons,
    needs_chatter,
    place_in_sight,
    screens,
    validate,
    values_so_far,
)
from obis.mcp.plan.around import Side
from obis.mcp.plan.notes import About, NoteText
from obis.mcp.plan.untangle import untangled
from obis.mcp.plan.validate import compares
from obis.mcp.proto import ProtoField
from obis.mcp.scenario import record_id
from obis.mcp.shots import Element

RISK = {"label": "Risk", "technical": "risk", "type": "char", "value": "High"}


def spec(*wanted: dict[str, Any], **prototype: Any) -> SpecPlan:
    """A plan of these screens, prepared as for its screenshots."""
    p = plan(base(prototype=prototype or None, sections=[{"title": "R", "screens": [*wanted]}]))
    heal(p)
    auto_prototype(p)
    validate(p)
    return p


def order(name: str, page: str = "/odoo/sales/1", **more: Any) -> dict[str, Any]:
    return {"name": name, "page": page, "model": "sale.order", **more}


def only_field(p: SpecPlan) -> ProtoField:
    assert p.prototype is not None
    [f] = p.prototype.fields
    return f


def shot(*elements: Element) -> ShotData:
    return ShotData(path="screenshots/a.png", png=png(1440, 900), map=[*elements])


@pytest.mark.parametrize("form_first", [True, False])
def test_a_field_told_on_a_form_and_on_a_list_is_put_on_both(form_first: bool) -> None:
    both = [
        order("form", new_fields=[{**RISK, "near": "partner_id"}]),
        order("list", "/odoo/sales", new_fields=[{**RISK, "near": "date_order"}]),
    ]
    f = only_field(spec(*(both if form_first else reversed(both))))
    assert (f.after, f.list_after) == ("partner_id", "date_order")


def test_a_new_model_may_be_called_by_its_real_name_everywhere() -> None:
    p = spec(
        {
            "name": "form",
            "page": "model:expense.request/1",
            "model": "expense.request",
            "scenario": {"open_form": "expense.sign"},
            "new_buttons": [{"label": "Submit", "states": ["Draft"]}],
        },
        models=[
            {"model": "x_request", "technical": "expense.request", "label": "R", "samples": [{}]},
            {"model": "x_sign", "technical": "expense.sign", "label": "S"},
        ],
        fields=[{"model": "expense.request", "name": "x_note", "label": "Note", "type": "char"}],
    )
    [screen] = screens(p)
    assert (screen.page, screen.model) == ("model:x_request/1", "x_request")
    assert screen.scenario is not None
    assert screen.scenario.open_form == "x_sign"
    assert p.prototype is not None
    assert {part.model for part in (*p.prototype.fields, *p.prototype.buttons)} == {"x_request"}


def test_odoo_s_own_page_keeps_its_model_when_a_new_one_is_told_as_it() -> None:
    p = spec(
        {"name": "today", "page": "/odoo/expenses", "model": "hr.expense"},
        models=[{"model": "x_line", "technical": "hr.expense", "label": "Line"}],
    )
    assert screens(p)[0].model == "hr.expense"


def test_a_new_field_whose_neighbour_is_hidden_goes_next_to_one_that_is_seen() -> None:
    p = spec(order("form", new_fields=[{**RISK, "near": "secret"}]))
    page = shot(
        el("label", "user_id", "Salesperson", 100, 300, 120, 24),
        el("field", "user_id", "", 300, 300, 200, 24),
    )
    [told] = place_in_sight(p, {"form": page})
    assert only_field(p).after == "user_id"
    assert "secret" in told


def test_a_new_column_not_seen_goes_after_a_column_that_is() -> None:
    p = spec(order("list", "/odoo/sales", new_fields=[{**RISK, "near": "secret"}]))
    page = shot(
        el("column", "name", "Number", 0, 100, 90, 200),
        el("column", "partner_id", "Customer", 90, 100, 90, 200),
        el("column", "total", "Total", 180, 100, 90, 200),
    )
    place_in_sight(p, {"list": page})
    assert only_field(p).list_after == "partner_id"


def test_a_field_on_its_picture_stays_where_it_was_asked() -> None:
    p = spec(order("form", new_fields=[{**RISK, "near": "partner_id"}]))
    page = shot(el("field", "x_risk", "High", 300, 300, 200, 24))
    assert place_in_sight(p, {"form": page}) == []
    assert only_field(p).after == "partner_id"


def hidden_on(p: SpecPlan) -> list[str]:
    hide_absent_buttons(p)
    return [s.name for s in screens(p) if s.scenario and "Send" in s.scenario.hide]


def test_a_conditional_button_is_only_on_the_pictures_that_tell_about_it() -> None:
    send = {"label": "Send", "invisible": "once sent"}
    p = spec(
        order("ready", new_buttons=[send]),
        order("sent", notes=[{"lines": ["Send is now hidden"]}]),
        order("refused", scenario={"popup": {"title": "Refused", "message": "Send again."}}),
        order("again", notes=[{"lines": ["Send is there again"]}]),
        {"name": "invoice", "page": "/odoo/invoices/1", "model": "account.move"},
    )
    assert hidden_on(p) == ["sent"]


def test_a_button_of_some_statuses_is_not_on_pictures_of_the_others() -> None:
    def request(name: str, status: str | None = None, **more: Any) -> dict[str, Any]:
        steps = [{"do": "write", "values": {"x_state": status}}] if status else []
        scenario = {"scenario": {"steps": steps}} if steps else {}
        return {"name": name, "page": "model:x_r/1", "model": "x_r", **scenario, **more}

    p = spec(
        request("form", new_buttons=[{"label": "Send", "states": ["Draft"]}]),
        request("draft", "Draft"),
        request("paid", "Paid"),
        models=[{"model": "x_r", "label": "R", "samples": [{"x_name": "R1", "x_state": "Paid"}]}],
        fields=[
            {
                "model": "x_r",
                "name": "x_state",
                "label": "Status",
                "type": "selection",
                "selection": ["Draft", "Paid"],
            }
        ],
    )
    assert hidden_on(p) == ["paid"]


def test_a_value_stays_on_later_pictures_of_the_record_unless_they_give_another() -> None:
    p = spec(
        order("first", new_fields=[{**RISK, "near": "partner_id"}]),
        order("later", new_fields=[{**RISK, "technical": "limit", "near": "partner_id"}]),
        order("lower", new_fields=[{**RISK, "near": "partner_id", "value": "Low"}]),
        order("written", scenario={"steps": [{"do": "write", "values": {"x_risk": "None"}}]}),
        order("other", "/odoo/sales/2"),
    )
    kept = values_so_far(p)
    assert kept["later"] == {"x_risk": "High"}
    assert not any(kept[name] for name in ("first", "lower", "written", "other"))


def test_a_note_about_words_of_a_message_needs_the_chatter() -> None:
    scenario = {"steps": [{"do": "message", "body": "Answer from the carrier:\naccepted"}]}
    note = {"lines": ["Logged in full"], "anchor": "Answer from the carrier"}
    p = spec(order("sent", scenario=scenario, notes=[note]), order("plain", scenario=scenario))
    assert [needs_chatter(p, s) for s in screens(p)] == [True, False]


PAGE_AND_POPUP = [
    el("field", "x_name", "EXR/2026/0001", 40, 100, 300, 40),
    el("dialog", "dialog", "Sign", 400, 300, 600, 300),
    el("field", "x_name", "Mitchell Admin", 420, 360, 300, 40),
]


def test_a_name_on_the_pop_up_and_behind_it_means_the_pop_up_s() -> None:
    found = anchors.locate(PAGE_AND_POPUP, anchors.parse_anchor("row:x_name"))
    assert found == Rect(420.0, 360.0, 300.0, 40.0)


def test_a_column_without_a_readable_title_is_found_by_its_cells() -> None:
    rows = [el("cell", "product_id", "Chair", 10, 100 + 30 * i, 200, 30) for i in range(2)]
    found = anchors.locate(rows, anchors.parse_anchor("column:product_id"))
    assert found == Rect(10.0, 100.0, 200.0, 60.0)


def test_the_chatter_is_its_latest_message() -> None:
    messages = [el("message", "", t, 900, y, 400, 50) for t, y in (("old", 300), ("new", 200))]
    assert anchors.locate(messages, anchors.parse_anchor("chatter")).y == 200.0


def test_notes_change_sides_until_no_arrow_crosses_another() -> None:
    """A column's arrow down through a button's arrow, or up through two fields'."""

    def about(side: Side, *box: float) -> About:
        return About(NoteText((), ("A rule of it",)), Rect(*box), side)

    notes = [
        about(Side.RIGHT, 700.0, 160.0, 200.0, 30.0),
        about(Side.RIGHT, 700.0, 200.0, 200.0, 30.0),
        about(Side.TOP, 1000.0, 400.0, 60.0, 130.0),
        about(Side.RIGHT, 700.0, 600.0, 100.0, 30.0),
    ]
    _, spots = untangled(notes, Rect(0.0, 0.0, 1300.0, 700.0))
    assert crossing_arrows([s.path for s in spots]) == []


def test_steps_with_an_aside_are_not_a_comparison() -> None:
    assert not compares("Draft > Review > Settlement (advances only) > Paid")
    assert compares("amount > limit")


@pytest.mark.parametrize(
    ("page", "record"),
    [("/odoo/sales/7", 7), ("/odoo/action-384", None), ("/web#model=x&id=12", 12)],
)
def test_the_number_of_an_action_is_not_a_record(page: str, record: int | None) -> None:
    assert record_id(page) == record
