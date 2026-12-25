"""New models of a plan: what the tool completes for the assistant, and the screens made
for them."""

from typing import Any
from xml.etree import ElementTree

import pytest
from plan_helpers import base, el, new_scene, plan, quotation, texts

from obis.mcp.errors import ToolError
from obis.mcp.plan import (
    SpecPlan,
    auto_prototype,
    build,
    heal,
    tell_new_models,
    validate,
    wanted_fields,
)
from obis.mcp.plan.schema import Screen
from obis.mcp.proto import Prototype
from obis.mcp.proto_views import form_field, model_views


def contract_plan(**screen: Any) -> SpecPlan:
    """A contract with its lines in a tab, and one screen showing it."""
    return plan(
        base(
            prototype={
                "models": [
                    {
                        "model": "x_contract",
                        "label": "Contracts",
                        "technical": "contract.project",
                        "menu": "Contract Project > Contracts",
                        "name_label": "Contract Number",
                        "samples": [{"x_name": "C1", "x_state": "Draft"}],
                    },
                    {"model": "x_line", "label": "Lines", "technical": "contract.line"},
                ],
                "fields": [
                    field("x_contract", "x_state", "selection", selection=["Draft", "In Progress"]),
                    field("x_contract", "x_order_id", "many2one", relation="purchase.order"),
                    field(
                        "x_contract", "x_line_ids", "one2many", relation="contract.line", tab="Work"
                    ),
                    field("x_contract", "x_dp", "float", tab="Down Payment"),
                    field("x_line", "x_volume", "float"),
                ],
            },
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "form",
                            "page": "model:x_contract/1",
                            "model": "x_contract",
                            **screen,
                        }
                    ],
                }
            ],
        )
    )


def field(model: str, name: str, kind: str, **more: Any) -> dict[str, Any]:
    label = name.removeprefix("x_").replace("_", " ").title()
    return {"model": model, "name": name, "label": label, "type": kind, **more}


def ready(p: SpecPlan) -> Prototype:
    heal(p)
    auto_prototype(p)
    validate(p)
    assert p.prototype is not None
    return p.prototype


def form_of(proto: Prototype) -> ElementTree.Element:
    return ElementTree.fromstring(model_views(proto, proto.models[0]).form)


def test_a_new_form_has_its_status_bar_tabs_and_lines_as_a_table() -> None:
    form = form_of(ready(contract_plan()))
    assert form.find("header/field[@name='x_state']") is not None
    title = form.find(".//h1/field")
    assert title is not None
    assert title.get("string") == "Contract Number"
    assert [page.get("string") for page in form.iter("page")] == ["Work", "Down Payment"]
    columns = form.findall(".//page[@string='Work']/field[@name='x_line_ids']/list/field")
    assert [c.get("name") for c in columns] == ["x_name", "x_volume"]
    assert form.find("sheet/group//field[@name='x_dp']") is None, "only in its tab"


def test_lines_get_the_field_that_points_back_to_their_document() -> None:
    proto = ready(contract_plan())
    lines = next(f for f in proto.fields if f.name == "x_line_ids")
    back = next(f for f in proto.fields if f.model == "x_line" and f.name == lines.inverse)
    assert (lines.relation, back.field_type, back.relation) == ("x_line", "many2one", "x_contract")


def test_the_field_pointing_back_is_not_made_twice() -> None:
    p = contract_plan()
    assert p.prototype is not None
    own = field("x_line", "x_contract_id", "many2one", relation="x_contract")
    p.prototype.fields.append(type(p.prototype.fields[0]).model_validate(own))
    proto = ready(p)
    lines = next(f for f in proto.fields if f.name == "x_line_ids")
    assert lines.inverse == "x_contract_id"
    assert sum(f.relation == "x_contract" for f in proto.fields) == 1


def test_a_button_is_only_seen_in_its_statuses() -> None:
    submit = {"label": "Submit", "states": ["In Progress"]}
    p = contract_plan(new_buttons=[submit, {"label": "Print"}])
    form = form_of(ready(p))
    hidden = {b.get("string"): b.get("invisible") for b in form.iter("button")}
    assert hidden == {
        # The screen that tells about it shows a Draft contract: it is seen there too.
        "Submit": "x_state not in ('in_progress', 'draft',)",
        "Print": None,
    }


def test_lines_of_a_model_that_exists_are_refused() -> None:
    p = contract_plan()
    assert p.prototype is not None
    p.prototype.fields[2].relation = "sale.order.line"
    with pytest.raises(ToolError, match="must be a new model"):
        ready(p)


def test_a_long_list_hides_the_last_columns_unless_a_note_points_at_one() -> None:
    p = contract_plan(notes=[{"anchor": "column:x_f15", "lines": ["computed"]}])
    assert p.prototype is not None
    kind = type(p.prototype.fields[0])
    for i in range(16):
        p.prototype.fields.append(kind.model_validate(field("x_contract", f"x_f{i}", "float")))
    proto = ready(p)
    columns = ElementTree.fromstring(model_views(proto, proto.models[0]).list)
    hidden = [c.get("name") for c in columns if c.get("optional") == "hide"]
    assert hidden == ["x_f11", "x_f12", "x_f13", "x_f14"]


def test_amounts_keep_their_currency_out_of_sight() -> None:
    p = contract_plan()
    assert p.prototype is not None
    kind = type(p.prototype.fields[0])
    p.prototype.fields.append(kind.model_validate(field("x_line", "x_total", "monetary")))
    proto = ready(p)
    lines = next(f for f in proto.fields if f.name == "x_line_ids")
    assert '<field name="x_currency_id" column_invisible="1"/>' in form_field(proto, lines)


def told(screen: Screen) -> list[str]:
    return [f.label for f in screen.new_fields]


def test_every_new_field_is_told_once_on_its_form_or_its_tab() -> None:
    p = contract_plan()
    ready(p)
    tell_new_models(p)
    form, *tabs = p.sections[0].screens
    assert told(form) == ["Contract Number", "State", "Order Id"]
    assert [(s.tab, told(s)) for s in tabs] == [
        ("Work", ["Line Ids", "Name", "Volume"]),
        ("Down Payment", ["Dp"]),
    ]


def test_a_tab_already_in_the_plan_is_not_pictured_twice() -> None:
    p = contract_plan()
    own = p.sections[0].screens[0].model_copy(deep=True)
    own.name, own.tab = "work", "Work"
    p.sections[0].screens.append(own)
    ready(p)
    tell_new_models(p)
    assert sorted(s.tab or "" for s in p.sections[0].screens) == ["", "Down Payment", "Work"]
    assert told(own) == ["Line Ids", "Name", "Volume"]


def test_a_note_about_a_new_field_joins_the_field_s_own_note() -> None:
    p = contract_plan(notes=[{"anchor": "x_order_id", "lines": ["Only confirmed orders"]}])
    ready(p)
    tell_new_models(p)
    form = p.sections[0].screens[0]
    order = next(f for f in form.new_fields if f.technical == "x_order_id")
    assert "Only confirmed orders" in (order.extra or "")
    assert form.notes == []


def test_a_new_field_note_says_its_type_and_rules_without_technical_name() -> None:
    p = contract_plan()
    assert p.prototype is not None
    p.prototype.fields[1].rules = ["Required", "Only confirmed orders"]
    ready(p)
    tell_new_models(p)
    p.sections[0].screens = p.sections[0].screens[:1]
    shot = quotation()
    for n, name in enumerate(("x_name", "x_state", "x_order_id")):
        shot.map.append(el("field", name, "x", 300, 400 + 60 * n, 200, 24))
    scene = new_scene()
    build(scene, p, {"form": shot})
    wanted = '[New] "Order Id"\n- Many2one to purchase.order\n- Required\n- Only confirmed orders'
    assert wanted in texts(scene)


def test_a_column_a_note_points_at_opens_its_tab() -> None:
    p = contract_plan(notes=[{"anchor": "column:x_volume", "lines": ["from the order"]}])
    assert "x_volume" in wanted_fields(p.sections[0].screens[0])


def test_the_same_field_name_on_another_new_model_is_made_too() -> None:
    p = contract_plan()
    assert p.prototype is not None
    p.prototype.models.append(
        type(p.prototype.models[0]).model_validate({"model": "x_cop", "label": "COP"})
    )
    screen = p.sections[0].screens[0].model_copy(deep=True)
    screen.name, screen.page, screen.model = "cop", "model:x_cop/new", "x_cop"
    screen.new_fields = [
        type(
            contract_plan(new_fields=[{"label": "a", "technical": "a", "type": "char"}])
            .sections[0]
            .screens[0]
            .new_fields[0]
        ).model_validate(
            {"label": "State", "technical": "state", "type": "selection (Draft, Sent)"}
        )
    ]
    p.sections[0].screens.append(screen)
    proto = ready(p)
    state = next(f for f in proto.fields if f.model == "x_cop")
    assert (state.name, state.selection) == ("x_state", ["Draft", "Sent"])


def test_a_new_field_opens_its_tab_by_the_name_it_has_on_the_database() -> None:
    p = contract_plan(new_fields=[{"label": "Dp", "technical": "dp", "type": "float"}])
    assert wanted_fields(p.sections[0].screens[0]) == ["x_dp"]


def test_the_button_of_one_status_is_the_main_one_and_comes_first() -> None:
    p = contract_plan(
        new_buttons=[
            {"label": "Cancel", "states": ["Draft", "In Progress"]},
            {"label": "Submit", "states": ["Draft"]},
        ]
    )
    buttons = list(form_of(ready(p)).iter("button"))
    assert [(b.get("string"), b.get("class")) for b in buttons] == [
        ("Submit", "btn-primary"),
        ("Cancel", None),
    ]


def test_one_field_told_under_two_names_is_made_once() -> None:
    order = {"label": "Order Id", "technical": "purchase_id", "type": "many2one (purchase.order)"}
    volume = {"label": "Volume", "technical": "qty", "type": "float on x_line"}
    p = contract_plan(new_fields=[order, volume])
    before = len(contract_plan().prototype.fields)  # type: ignore[union-attr]
    proto = ready(p)
    told = p.sections[0].screens[0].new_fields
    assert [f.technical for f in told] == ["order_id", "volume"]
    assert [f.name for f in proto.fields if f.model == "x_contract"].count("x_purchase_id") == 0
    assert len(proto.fields) == before + 1, "only the lines' link back is added"


def test_a_link_told_without_its_model_gets_it_from_the_prototype() -> None:
    p = contract_plan(new_fields=[{"label": "Order", "technical": "order_id", "type": "many2one"}])
    ready(p)
    assert p.sections[0].screens[0].new_fields[0].field_type == "many2one (purchase.order)"


def test_a_named_link_back_that_is_missing_is_made() -> None:
    p = contract_plan()
    assert p.prototype is not None
    p.prototype.fields[2].inverse = "x_parent_id"
    proto = ready(p)
    back = next(f for f in proto.fields if f.name == "x_parent_id")
    assert (back.model, back.field_type, back.relation) == ("x_line", "many2one", "x_contract")


def test_two_existing_documents_can_get_a_field_of_the_same_name() -> None:
    def screen(name: str, model: str, near: str) -> dict[str, Any]:
        code = {"near": near, "label": "Code", "technical": "short_code", "type": "char"}
        return {"name": name, "page": f"/odoo/{name}/1", "model": model, "new_fields": [code]}

    screens = [screen("company", "res.company", "vat"), screen("team", "crm.team", "user_id")]
    p = SpecPlan.model_validate(
        {
            "title": "T",
            "need": "N",
            "version": "20.0",
            "sections": [{"title": "Setup", "screens": screens}],
        }
    )
    made = [(f.model, f.name, f.after) for f in ready(p).fields]
    assert made == [
        ("res.company", "x_short_code", "vat"),
        ("crm.team", "x_short_code", "user_id"),
    ]


def listed(**screen: Any) -> SpecPlan:
    """The contract plan with a picture of the list before the form."""
    p = contract_plan()
    page = {"name": "list", "page": "model:x_contract", "model": "x_contract", **screen}
    p.sections[0].screens.insert(0, Screen.model_validate(page))
    return p


def test_a_note_on_the_list_stays_there_and_the_form_still_tells_the_field() -> None:
    p = listed(notes=[{"anchor": "column:x_order_id", "lines": ["Search by order"]}])
    ready(p)
    tell_new_models(p)
    the_list, form = p.sections[0].screens[:2]
    assert [n.lines for n in the_list.notes] == [["Search by order"]]
    told = next(f for f in form.new_fields if f.technical == "x_order_id")
    assert "Search by order" not in (told.extra or "")


def test_a_button_on_a_list_is_shown_over_ticked_rows_and_not_on_the_form() -> None:
    p = listed(new_buttons=[{"label": "Confirm Selected"}])
    proto = ready(p)
    views = model_views(proto, proto.models[0])
    assert "Confirm Selected" in views.list
    assert "Confirm Selected" not in views.form
    scenario = p.sections[0].screens[0].scenario
    assert scenario is not None
    assert scenario.select == 2


def test_a_field_on_an_existing_list_is_a_column_and_on_settings_a_form_field() -> None:
    new = {"near": "partner_id", "label": "Risk", "technical": "x_risk", "type": "char"}
    screens = [
        {"name": "orders", "page": "/odoo/sales", "model": "sale.order", "new_fields": [new]},
        {
            "name": "settings",
            "page": "/odoo/action-sale.action_sale_config_settings",
            "model": "res.config.settings",
            "new_fields": [{**new, "technical": "x_limit"}],
        },
    ]
    proto = ready(plan(base(sections=[{"title": "R", "screens": screens}])))
    column, setting = proto.fields
    assert (column.after, column.list_after) == (None, "partner_id")
    assert (setting.after, setting.list_after) == ("partner_id", None)


def test_a_new_model_gets_a_chatter_when_a_scenario_logs_a_message() -> None:
    message = {"steps": [{"do": "message", "body": "Sent"}]}
    proto = ready(contract_plan(scenario=message))
    assert "<chatter/>" in model_views(proto, proto.models[0]).form
    silent = ready(contract_plan())
    assert "<chatter/>" not in model_views(silent, silent.models[0]).form
