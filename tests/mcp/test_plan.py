"""The spec builder: a plan in, a laid-out diagram out, with nothing overlapping."""

import itertools

import pytest
from plan_helpers import (
    across_image,
    base,
    el,
    find_text,
    live,
    new_scene,
    of_type,
    plan,
    points,
    quotation,
    sample,
    shots,
    texts,
    vertical_runs,
)

from obis.excalidraw import Placement
from obis.mcp.errors import ToolError
from obis.mcp.plan import (
    TAG,
    auto_prototype,
    build,
    crossing_arrows,
    heal,
    needs_chatter,
    overlapping_arrows,
    screens,
    validate,
)
from obis.mcp.shots import PopupFailed


def error_of(p, given) -> str:
    with pytest.raises(ToolError) as e:
        build(new_scene(), p, given)
    return str(e.value)


def validation_error(p) -> str:
    with pytest.raises(ToolError) as e:
        validate(p)
    return str(e.value)


def test_builds_the_whole_spec_in_one_go_without_overlaps() -> None:
    scene = new_scene()
    report = build(scene, sample(), shots("today", "expected"))
    assert report.warnings == []
    t = texts(scene)
    for want in (
        "Delivery deadline on quotations",
        "1. Sales > Orders > Quotation",
        "2. Quotation form",
        "Model sale.order - CURRENT",
        "Test cases",
    ):
        assert want in t
    assert [x[:7] for x in t if x.startswith("[ ]")] == ["[ ] 1. ", "[ ] 2. "]
    assert any(x.startswith('[New] "Delivery Deadline"') for x in t)
    assert not any(x in ("Delivery Deadline", "12/20/2026") for x in t)
    for e in live(scene):
        if e["type"] == "text" and e.get("containerId") is None:
            assert scene.overlapping(e["id"]) == [], e["text"]


def test_requirements_of_one_flow_go_down_the_page() -> None:
    scene = new_scene()
    build(scene, sample(), shots("today", "expected"))
    all_ = live(scene)
    first, second, tests = (find_text(all_, s) for s in ("1. ", "2. ", "Test cases"))
    assert first["y"] < second["y"] < tests["y"]
    assert first["x"] == second["x"]


def test_each_menu_gets_its_own_column_side_by_side() -> None:
    p = sample()
    p.sections[0].menu, p.sections[1].menu = "Orders", "Deliveries"
    scene = new_scene()
    build(scene, p, shots("today", "expected"))
    all_ = live(scene)
    orders, deliveries = find_text(all_, "Orders"), find_text(all_, "Deliveries")
    assert orders["y"] == deliveries["y"]
    pictures = sorted(of_type(all_, "image"), key=lambda e: e["x"])
    assert pictures[0]["x"] + pictures[0]["width"] < deliveries["x"]
    assert pictures[1]["x"] > deliveries["x"]


def test_the_flow_is_on_top_and_the_access_rights_at_the_end() -> None:
    p = sample()
    raw = p.model_dump(by_alias=True) | {
        "flow": [{"title": "Quotation", "lines": ["confirmed"]}, {"title": "Delivery"}],
        "access": [{"role": "Salesperson", "can": ["Create"], "cannot": ["Delete"]}],
    }
    scene = new_scene()
    build(scene, plan(raw), shots("today", "expected"))
    all_ = live(scene)
    order = ["1. Quotation", "1. Sales >", "Access rights", "Test cases"]
    tops = [find_text(all_, s)["y"] for s in order]
    assert tops == sorted(tops)
    assert find_text(all_, "1. Quotation")["y"] == find_text(all_, "2. Delivery")["y"]
    role, can, cannot = (find_text(all_, s) for s in ("Salesperson", "- Create", "- Delete"))
    assert role["y"] == can["y"] == cannot["y"]
    assert role["x"] < can["x"] < cannot["x"]


def test_a_header_button_gets_its_note_above_the_screenshot() -> None:
    scene = new_scene()
    build(scene, sample(), shots("today", "expected"))
    all_ = live(scene)
    image = of_type(all_, "image")[0]
    note = find_text(all_, "Confirm is allowed")
    assert note["y"] + note["height"] < image["y"], "note above the screenshot"
    assert note["x"] < image["x"] + image["width"] / 3.0, "over the button"
    assert image["customData"]["source"] == "screenshots/quotation.png"
    assert any(e["opacity"] == 100 for e in of_type(all_, "rectangle"))


def test_links_are_red_dashed_arrows_between_screens() -> None:
    scene = new_scene()
    build(scene, sample(), shots("today", "expected"))
    dashed = [e for e in of_type(live(scene), "arrow") if e["strokeStyle"] == "dashed"]
    assert len(dashed) == 1
    assert dashed[0]["strokeColor"] == "#e03131"


def test_horizontal_requirements_put_screens_in_a_row() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "Current vs expected",
                    "horizontal": True,
                    "screens": [
                        {"name": "a", "page": "/odoo", "caption": "CURRENT"},
                        {"name": "b", "page": "/odoo", "caption": "EXPECTED"},
                    ],
                }
            ]
        )
    )
    scene = new_scene()
    build(scene, p, shots("a", "b"))
    images = of_type(live(scene), "image")
    assert images[0]["y"] == images[1]["y"]
    assert images[1]["x"] > images[0]["x"] + 700.0


def test_side_by_side_is_the_same_as_horizontal() -> None:
    p = plan(base(sections=[{"title": "S", "side_by_side": True, "screens": []}]))
    assert p.sections[0].horizontal


def test_a_new_plan_replaces_the_last_build_but_keeps_hand_made_elements() -> None:
    scene = new_scene()
    build(scene, sample(), shots("today", "expected"))
    mine = scene.add_text("my own note", Placement())
    before = len(scene.tagged(TAG))
    build(scene, sample(), shots("today", "expected"))
    assert len(scene.tagged(TAG)) == before, "no duplicates"
    assert "my own note" in texts(scene)
    assert mine not in scene.tagged(TAG)


def test_an_unknown_anchor_is_a_warning_and_the_note_is_still_written() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "S",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo",
                            "notes": [
                                {"lines": ["about nothing"], "anchor": "button:does_not_exist"}
                            ],
                        }
                    ],
                }
            ]
        )
    )
    scene = new_scene()
    report = build(scene, p, shots("a"))
    assert len(report.warnings) == 1
    assert "does_not_exist" in report.warnings[0]
    assert "about nothing" in texts(scene)


def test_plan_mistakes_are_explained() -> None:
    dup = plan(
        base(
            sections=[
                {
                    "title": "S",
                    "screens": [{"name": "a", "page": "/x"}, {"name": "a", "page": "/y"}],
                }
            ]
        )
    )
    assert "unique" in validation_error(dup)
    link = plan(
        base(
            sections=[{"title": "S", "screens": [{"name": "a", "page": "/x"}]}],
            links=[{"from": "a", "to": "zz"}],
        )
    )
    assert "zz" in validation_error(link)
    code = plan(base(sections=[{"title": "S", "text": ["Then record.action_cancel()"]}]))
    validate(code)
    report = build(new_scene(), code, {})
    assert any("business words" in w for w in report.warnings)


def test_a_long_text_is_told_but_never_refuses_the_plan() -> None:
    long = plan(
        base(
            sections=[
                {
                    "title": "S",
                    "text": list("123456789"),
                }
            ]
        )
    )
    validate(long)
    assert any("9 lines" in w for w in build(new_scene(), long, {}).warnings)


def test_a_prototyped_field_is_outlined_where_it_really_is() -> None:
    p = plan(
        base(
            prototype={
                "fields": [
                    {
                        "model": "sale.order",
                        "name": "x_delivery_deadline",
                        "label": "Delivery Deadline",
                        "type": "date",
                        "after": "validity_date",
                    }
                ]
            },
            sections=[
                {
                    "title": "S",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/3",
                            "new_fields": [
                                {
                                    "near": "validity_date",
                                    "label": "Delivery Deadline",
                                    "value": "12/20/2026",
                                    "technical": "x_delivery_deadline",
                                    "type": "date",
                                }
                            ],
                        }
                    ],
                }
            ],
        )
    )
    shot = quotation()
    shot.map.append(el("label", "x_delivery_deadline", "Delivery Deadline", 100, 340, 150, 24))
    shot.map.append(el("field", "x_delivery_deadline", "", 300, 340, 200, 24))
    scene = new_scene()
    report = build(scene, p, {"a": shot})
    assert report.warnings == []
    t = texts(scene)
    assert "Delivery Deadline" not in t, "no fake label: the real one is on the screen"
    assert any(x.startswith('[New] "Delivery Deadline"') for x in t)
    drawn = live(scene)
    note = find_text(drawn, '[New] "Delivery Deadline"')
    outlines = [e for e in of_type(drawn, "rectangle") if e["strokeColor"] == note["strokeColor"]]
    assert outlines, "the field's outline has its note's colour"


def test_a_prototype_page_must_name_a_new_model() -> None:
    p = plan(base(sections=[{"title": "S", "screens": [{"name": "a", "page": "model:x_matrix"}]}]))
    assert "x_matrix" in validation_error(p)


def test_notes_follow_the_order_of_what_they_point_at_so_arrows_do_not_cross() -> None:
    scene = new_scene()
    build(scene, sample(), shots("today", "expected"))
    all_ = live(scene)
    note = find_text(all_, '[New] "Delivery Deadline"')
    assert find_text(all_, "Blocked if the")["y"] < note["y"]


def test_a_single_requirement_needs_no_frame() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "Revise a quotation",
                    "text": ["1. Click", "2. A copy opens"],
                    "screens": [
                        {"name": "a", "page": "/odoo/sales/3"},
                        {"name": "b", "page": "/odoo/sales"},
                    ],
                }
            ]
        )
    )
    scene = new_scene()
    build(scene, p, shots("a", "b"))
    assert not any((e.get("customData") or {}).get("frame") is True for e in live(scene))


def test_a_long_note_pushes_the_next_screen_of_a_row_to_the_right() -> None:
    long_line = "A rather long note line that is much wider than the usual notes column is"
    p = plan(
        base(
            sections=[
                {
                    "title": "Both PDFs",
                    "horizontal": True,
                    "screens": [
                        {"name": "a", "page": "/odoo", "notes": [{"lines": [long_line]}]},
                        {"name": "b", "page": "/odoo"},
                    ],
                }
            ]
        )
    )
    scene = new_scene()
    report = build(scene, p, shots("a", "b"))
    assert report.warnings == []
    all_ = live(scene)
    note = find_text(all_, "A rather long")
    assert of_type(all_, "image")[1]["x"] > note["x"] + note["width"]


def test_new_fields_left_out_of_the_prototype_are_prototyped_for_real() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "Limit",
                    "screens": [
                        {
                            "name": "team",
                            "page": "/odoo/action-sales_team.crm_team_action_config/1",
                            "model": "crm.team",
                            "new_fields": [
                                {
                                    "near": "user_id",
                                    "label": "Max. Discount (%)",
                                    "technical": "max_discount",
                                    "type": "float",
                                },
                                {
                                    "near": "user_id",
                                    "label": "Approver",
                                    "technical": "x_approver_id",
                                    "type": "many2one (res.users)",
                                },
                                {
                                    "near": "user_id",
                                    "label": "Lines",
                                    "technical": "line_ids",
                                    "type": "one2many",
                                },
                            ],
                        }
                    ],
                }
            ]
        )
    )
    auto_prototype(p)
    assert p.prototype is not None
    fields = p.prototype.fields
    assert [(f.name, f.field_type, f.relation) for f in fields] == [
        ("x_max_discount", "float", None),
        ("x_approver_id", "many2one", "res.users"),
    ], "a one2many cannot be made as data: it keeps its note"
    assert all(f.model == "crm.team" and f.after == "user_id" for f in fields)


def test_a_new_field_missing_from_its_screenshot_stops_the_build() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/1",
                            "new_fields": [
                                {
                                    "near": "validity_date",
                                    "label": "Deadline",
                                    "value": "12/20",
                                    "technical": "x_deadline",
                                    "type": "date",
                                }
                            ],
                        }
                    ],
                }
            ]
        )
    )
    assert '"Deadline" is not on the screenshot' in error_of(p, shots("a"))


def test_a_new_button_is_prototyped_and_must_be_on_its_screenshot() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/1",
                            "model": "sale.order",
                            "new_buttons": [
                                {
                                    "label": "Ask Approval",
                                    "after": "action_confirm",
                                    "invisible": "unless in Draft",
                                }
                            ],
                        }
                    ],
                }
            ]
        )
    )
    auto_prototype(p)
    assert p.prototype is not None
    buttons = p.prototype.buttons
    assert [(b.model, b.label) for b in buttons] == [("sale.order", "Ask Approval")]
    assert '"Ask Approval" is not on the screenshot' in error_of(p, shots("a"))
    shot = quotation()
    shot.map.append(el("button", "42", "Ask Approval", 140, 120, 90, 30))
    scene = new_scene()
    build(scene, p, {"a": shot})
    assert '[New] Button "Ask Approval"\n- Invisible unless in Draft' in texts(scene)


def _header_shot():
    shot = quotation()
    shot.map.append(el("button", "action_a", "Ask", 140, 120, 60, 30))
    shot.map.append(el("button", "action_b", "Reject", 210, 120, 60, 30))
    return shot


def _one_screen(notes: list, **screen) -> dict:
    return base(
        sections=[
            {
                "title": "R",
                "screens": [{"name": "a", "page": "/odoo/sales/1", "notes": notes, **screen}],
            }
        ]
    )


def test_notes_always_get_arrows_never_numbers() -> None:
    p = plan(
        _one_screen(
            [
                {"lines": ["Confirm hidden while waiting"], "anchor": "action_confirm"},
                {"lines": ["New: Ask Approval"], "anchor": "action_a"},
                {"lines": ["New: Reject"], "anchor": "action_b"},
            ]
        )
    )
    scene = new_scene()
    build(scene, p, {"a": _header_shot()})
    assert not any(t.startswith("1. Confirm") or t == "1" for t in texts(scene))
    assert len(of_type(live(scene), "arrow")) == 3, "one arrow per note"


def test_each_element_gets_its_own_colour_and_conditions_are_orange() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "Approve",
                    "note": "NOTE: only when an approver is set",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/1",
                            "condition": "IF APPROVED",
                            "notes": [
                                {"lines": ["New: Expiration rule"], "anchor": "validity_date"},
                                {"lines": ["User clicks Confirm"], "anchor": "action_confirm"},
                            ],
                        },
                        {
                            "name": "b",
                            "page": "/odoo/sales/1",
                            "notes": [
                                {"lines": ["Status becomes Ready"], "anchor": "validity_date"}
                            ],
                        },
                    ],
                }
            ]
        )
    )
    scene = new_scene()
    build(scene, p, shots("a", "b"))
    all_ = live(scene)
    a = find_text(all_, "New: Expiration")["strokeColor"]
    b = find_text(all_, "User clicks")["strokeColor"]
    assert a != b, "neighbours differ"
    for c in (a, b):
        assert c != "#f08c00", "orange is kept for conditions"
        assert any(e["strokeColor"] == c for e in of_type(all_, "rectangle"))
    assert find_text(all_, "IF APPROVED")["strokeColor"] == "#f08c00"
    assert find_text(all_, "NOTE: only when")["strokeColor"] == "#f08c00"


def test_a_note_can_sit_left_of_the_screenshot() -> None:
    p = plan(
        _one_screen(
            [
                {"lines": ["User clicks Confirm"], "anchor": "action_confirm", "side": "left"},
                {"lines": ["Expiration rule"], "anchor": "validity_date", "side": "right"},
            ]
        )
    )
    scene = new_scene()
    report = build(scene, p, shots("a"))
    assert report.warnings == []
    all_ = live(scene)
    ix = of_type(all_, "image")[0]["x"]
    left = find_text(all_, "User clicks")
    assert left["x"] + left["width"] < ix, "left note left of the image"
    assert find_text(all_, "Expiration rule")["x"] > ix


def test_a_flow_arrow_goes_from_a_button_on_one_screen_to_the_next_screen() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {"name": "draft", "page": "/odoo/sales/1"},
                        {"name": "ready", "page": "/odoo/sales/1"},
                    ],
                }
            ],
            links=[
                {
                    "from": "draft",
                    "from_anchor": "action_confirm",
                    "to": "ready",
                    "label": "Mark as To Do",
                }
            ],
        )
    )
    scene = new_scene()
    report = build(scene, p, shots("draft", "ready"))
    assert report.warnings == []
    all_ = live(scene)
    arrow = of_type(all_, "arrow")[0]
    first = min(of_type(all_, "image"), key=lambda e: e["y"])
    assert first["y"] < arrow["y"] < first["y"] + first["height"] / 2.0, "at the button"
    assert first["x"] < arrow["x"] < first["x"] + first["width"] / 2.0
    assert any(e["strokeColor"] == arrow["strokeColor"] for e in of_type(all_, "rectangle"))
    find_text(all_, "Mark as To Do")


def test_note_sides_must_be_known_words() -> None:
    p = plan(_one_screen([{"lines": ["x"], "side": "middle"}]))
    assert "side" in validation_error(p)


def _row_of(*names: str) -> list:
    return [
        {
            "title": "R",
            "horizontal": True,
            "screens": [{"name": n, "page": "/odoo/sales/1"} for n in names],
        }
    ]


def test_no_arrow_is_drawn_round_a_screenshot_in_the_way() -> None:
    p = plan(
        base(
            sections=_row_of("ready", "done", "draft"),
            links=[
                {"from": "ready", "from_anchor": "action_confirm", "to": "draft", "label": "Reject"}
            ],
        )
    )
    scene = new_scene()
    report = build(scene, p, shots("ready", "done", "draft"))
    assert any("is not drawn" in w for w in report.warnings)
    assert of_type(live(scene), "arrow") == []


def test_a_plain_link_over_another_screen_is_reported_not_drawn() -> None:
    p = plan(
        base(sections=_row_of("a", "b", "c"), links=[{"from": "a", "to": "c", "label": "rule"}])
    )
    report = build(new_scene(), p, shots("a", "b", "c"))
    assert any("is not drawn" in w for w in report.warnings)


def test_a_clean_spec_has_no_layout_warning() -> None:
    assert build(new_scene(), sample(), shots("today", "expected")).warnings == []


def test_notes_spread_around_the_screenshot_without_overlapping() -> None:
    shot = _header_shot()
    shot.map.append(el("cell", "price_unit", "10.00", 700, 820, 80, 24))
    p = plan(
        _one_screen(
            [
                {
                    "lines": ['New Button "Reject"', "Invisible: if Status is NOT To Approve"],
                    "anchor": "action_b",
                },
                {"lines": ["Confirm hidden while waiting"], "anchor": "action_confirm"},
                {
                    "lines": ['New Button "Ask"', "Invisible: if no discount above max"],
                    "anchor": "action_a",
                },
                {"lines": ["Unit price: read-only"], "anchor": "cell:price_unit"},
            ]
        )
    )
    scene = new_scene()
    report = build(scene, p, {"a": shot})
    assert report.warnings == []
    all_ = live(scene)
    image = of_type(all_, "image")[0]
    iy = image["y"]
    for t in ("Confirm hidden", 'New Button "Ask"', 'New Button "Reject"'):
        n = find_text(all_, t)
        assert n["y"] + n["height"] < iy, f"{t} above"
    assert find_text(all_, "Confirm hidden")["x"] < find_text(all_, 'New Button "Ask"')["x"]
    assert find_text(all_, "Unit price")["y"] > iy + image["height"]


def test_a_screen_can_show_an_example_record_of_a_new_model() -> None:
    p = plan(
        base(
            prototype={
                "models": [
                    {"model": "x_request", "label": "Request", "samples": [{"x_name": "MR/0001"}]}
                ]
            },
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {"name": "list", "page": "model:x_request"},
                        {"name": "form", "page": "model:x_request/1"},
                        {"name": "new", "page": "model:x_request/new"},
                    ],
                }
            ],
        )
    )
    validate(p)
    bad = plan(
        base(sections=[{"title": "R", "screens": [{"name": "a", "page": "model:x_other/1"}]}])
    )
    with pytest.raises(ToolError):
        validate(bad)


def test_a_popup_odoo_could_not_open_is_drawn_beside_the_screen() -> None:
    shot = quotation()
    shot.problems.append(PopupFailed("/odoo/sales/1", "no dialog"))
    popup = {
        "title": "Validation Error",
        "message": "Discount above the team maximum",
        "buttons": ["Ok"],
    }
    p = plan(_one_screen([], scenario={"popup": popup}))
    scene = new_scene()
    build(scene, p, {"a": shot})
    assert any(
        t.startswith("Validation Error") and "Discount above" in t and "[ Ok ]" in t
        for t in texts(scene)
    )


def test_notes_of_a_crowded_form_stay_beside_the_screenshot_in_order() -> None:
    shot = quotation()
    notes = []
    for i in range(6):
        shot.map.append(el("field", f"f{i}", "x", 800, 300 + 20 * i, 150, 16))
        notes.append({"lines": [f"Note {i}", "second line", "third line"], "anchor": f"field:f{i}"})
    scene = new_scene()
    report = build(scene, plan(_one_screen(notes)), {"a": shot})
    assert report.warnings == []
    all_ = live(scene)
    image = of_type(all_, "image")[0]
    drawn = [find_text(all_, f"Note {i}") for i in range(6)]
    assert all(n["x"] > image["x"] + image["width"] for n in drawn), "never on the picture"
    tops = [n["y"] for n in drawn]
    assert tops == sorted(tops)


def test_a_new_field_note_lists_its_rules_in_plain_words() -> None:
    shot = quotation()
    shot.map.append(el("field", "request_date", "Dec 1", 300, 380, 200, 24))
    p = plan(
        base(
            prototype={
                "models": [
                    {
                        "model": "x_material_request",
                        "label": "Material Request",
                        "technical": "material.request",
                    }
                ]
            },
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "a",
                            "page": "model:x_material_request/1",
                            "model": "x_material_request",
                            "new_fields": [
                                {
                                    "near": "x_name",
                                    "label": "Request Date",
                                    "technical": "request_date",
                                    "type": "date",
                                    "default": "today",
                                    "invisible": "when in Draft",
                                    "readonly": "once Approved",
                                }
                            ],
                        }
                    ],
                }
            ],
        )
    )
    scene = new_scene()
    build(scene, p, {"a": shot})
    all_ = texts(scene)
    assert (
        '[New] "Request Date"\n- Date\n- Read only once Approved\n- Default => today\n'
        "- Invisible when in Draft"
    ) in all_
    assert "New model Material Request (material.request): form view" in all_


def test_a_column_a_note_points_at_is_shown_even_when_hidden_by_default() -> None:
    p = plan(
        _one_screen(
            [
                {"lines": ["Disc.% (discount)"], "anchor": "column:discount"},
                {"lines": ["Total"], "anchor": "row:amount_total"},
            ],
            model="sale.order",
        )
    )
    auto_prototype(p)
    assert p.prototype is not None
    assert [(s.model, s.field) for s in p.prototype.shows] == [("sale.order", "discount")]


def _two_screens(links: list, horizontal: bool = False) -> dict:
    return base(
        sections=[
            {
                "title": "R",
                "horizontal": horizontal,
                "screens": [
                    {"name": "draft", "page": "/odoo/sales/1"},
                    {"name": "ready", "page": "/odoo/sales/1"},
                ],
            }
        ],
        links=links,
    )


CONFIRM_LINK = {
    "from": "draft",
    "from_anchor": "action_confirm",
    "to": "ready",
    "to_anchor": "validity_date",
    "label": "Confirm",
}


def test_a_link_between_stacked_screens_runs_down_the_margin() -> None:
    scene = new_scene()
    build(scene, plan(_two_screens([CONFIRM_LINK])), shots("draft", "ready"))
    all_ = live(scene)
    ix = of_type(all_, "image")[0]["x"]
    xs = [x for x, _ in points(of_type(all_, "arrow")[0])]
    assert any(x < ix for x in xs), f"{xs} vs image at {ix}"
    label = find_text(all_, "Confirm")
    assert label["x"] + label["width"] < ix


def test_rules_written_as_code_are_flagged_for_plain_words() -> None:
    shot = quotation()
    shot.map.append(el("field", "request_date", "Dec 1", 300, 380, 200, 24))
    p = plan(
        _one_screen(
            [{"anchor": "row:validity_date", "lines": ["shown if qty_invoiced > qty_received"]}],
            model="sale.order",
            new_fields=[
                {
                    "near": "validity_date",
                    "label": "Request Date",
                    "technical": "request_date",
                    "type": "date",
                    "readonly": "state != 'draft'",
                    "domain": "[('purchase_ok', '=', True)]",
                }
            ],
        )
    )
    w = "\n".join(build(new_scene(), p, {"a": shot}).warnings)
    assert "state != 'draft'" in w
    assert "Request Date" not in w, "the field's own name is fine"
    assert "purchase_ok" in w
    assert "qty_invoiced > qty_received" in w


def test_a_new_field_type_is_said_in_plain_words() -> None:
    shot = quotation()
    shot.map.append(el("field", "x_approver", "Mitchell", 300, 380, 200, 24))
    p = plan(
        _one_screen(
            [],
            model="sale.order",
            new_fields=[
                {
                    "near": "validity_date",
                    "label": "Approver",
                    "technical": "x_approver",
                    "type": "many2one (res.users)",
                }
            ],
        )
    )
    scene = new_scene()
    build(scene, p, {"a": shot})
    assert '[New] "Approver"\n- Many2one to res.users' in texts(scene)


def test_links_down_the_same_margin_take_their_own_lanes() -> None:
    also = {"from": "draft", "from_anchor": "action_confirm", "to": "ready", "label": "Also"}
    scene = new_scene()
    report = build(scene, plan(_two_screens([CONFIRM_LINK, also])), shots("draft", "ready"))
    runs = [r for arrow in vertical_runs(live(scene)) for r in arrow]
    for i, a in enumerate(runs):
        for b in runs[i + 1 :]:
            shared = abs(a[0] - b[0]) < 8.0 and a[1] < b[2] and b[1] < a[2]
            assert not shared, f"two arrows run on the same line: {a} {b}"
    assert not any("same line" in w for w in report.warnings)


def test_arrows_running_on_the_same_line_are_found() -> None:
    down = [(0.0, 0.0), (0.0, 100.0)]
    beside = [(3.0, 50.0), (3.0, 200.0)]
    apart = [(40.0, 0.0), (40.0, 100.0)]
    across = [(-50.0, 50.0), (50.0, 50.0)]
    along = [(10.0, 52.0), (80.0, 52.0)]
    assert overlapping_arrows([down, beside]) == [(0, 1)]
    assert overlapping_arrows([down, apart]) == []
    assert overlapping_arrows([down, across]) == []
    assert overlapping_arrows([across, along]) == [(0, 1)]


def test_links_between_screens_side_by_side_take_their_own_lanes() -> None:
    again = {**CONFIRM_LINK, "label": "Again"}
    p = plan(_two_screens([CONFIRM_LINK, again], horizontal=True))
    report = build(new_scene(), p, shots("draft", "ready"))
    assert not any("same line" in w for w in report.warnings)


def test_header_notes_that_would_drift_far_from_their_button_go_to_a_side_instead() -> None:
    shot = quotation()
    names = ["b1", "b2", "b3", "b4", "b5", "b6"]
    for i, n in enumerate(names):
        shot.map.append(el("button", n, n, 150 + i * 100, 120, 90, 30))
    notes = [
        {"anchor": f"button:{n}", "lines": [f"{n}: a rather long note about this button"]}
        for n in names
    ]
    scene = new_scene()
    build(scene, plan(_one_screen(notes)), {"a": shot})
    all_ = live(scene)
    image = of_type(all_, "image")[0]
    buttons_top = image["y"] + 120.0 * image["height"] / 900.0
    for a in of_type(all_, "arrow"):
        for _, y in points(a):
            assert y <= buttons_top + 1.0, f"an arrow goes down to {y}, buttons at {buttons_top}"


def test_the_chatter_is_kept_only_where_a_note_or_link_points_into_it() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "form",
                            "page": "/odoo/sales/1",
                            "notes": [{"anchor": "row:validity_date", "lines": ["x"]}],
                        },
                        {
                            "name": "todo",
                            "page": "/odoo/sales/1",
                            "notes": [{"anchor": "activity:Grant Approval", "lines": ["x"]}],
                        },
                        {"name": "linked", "page": "/odoo/sales/1"},
                    ],
                }
            ],
            links=[{"from": "form", "to": "linked", "to_anchor": "message:Approved"}],
        )
    )

    def needs(name: str) -> bool:
        return needs_chatter(p, next(s for s in screens(p) if s.name == name))

    assert not needs("form")
    assert needs("todo")
    assert needs("linked")


def test_method_report_and_group_names_are_flagged_but_field_names_are_fine() -> None:
    p = plan(
        _one_screen(
            [
                {
                    "anchor": "button:action_confirm",
                    "lines": ["Confirm Order (button_confirm)", "hidden unless Approved"],
                },
                {"lines": ["Purchase Order PDF (purchase.report_purchaseorder)"]},
                {"lines": ["Discounts (group_discount_per_so_line)"]},
                {"lines": ["Department (x_department_id), Total (amount_total)"]},
            ]
        )
    )
    w = "\n".join(build(new_scene(), p, shots("a")).warnings)
    assert "button_confirm" in w
    assert "purchase.report_purchaseorder" in w
    assert "group_discount_per_so_line" in w
    assert "x_department_id" not in w


def test_a_note_about_a_pop_up_s_button_starts_at_that_button() -> None:
    shot = quotation()
    shot.map.append(el("dialog", "dialog", "Approval needed", 300, 250, 840, 300))
    shot.map.append(el("dialog", "", "Ok", 700, 500, 60, 30))
    p = plan(_one_screen([{"anchor": "dialog:Ok", "lines": ["Shown when Confirm is clicked"]}]))
    scene = new_scene()
    build(scene, p, {"a": shot})
    drawn = live(scene)
    image, arrow = of_type(drawn, "image")[0], of_type(drawn, "arrow")[0]
    scale = image["width"] / 1440
    assert abs(arrow["x"] - (image["x"] + 760 * scale)) < 12.0
    assert abs(arrow["y"] - (image["y"] + 515 * scale)) < 12.0


def test_a_link_from_deep_inside_a_screen_leaves_from_its_border() -> None:
    def shot():
        s = quotation()
        s.map.append(el("field", "x_mid", "Mid", 620, 500, 120, 24))
        return s

    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {"name": "one", "page": "/odoo/sales/1"},
                        {"name": "two", "page": "/odoo/sales/1"},
                    ],
                }
            ],
            links=[
                {
                    "from": "one",
                    "from_anchor": "field:x_mid",
                    "to": "two",
                    "to_anchor": "field:x_mid",
                    "label": "copied",
                }
            ],
        )
    )
    scene = new_scene()
    build(scene, p, {"one": shot(), "two": shot()})
    all_ = live(scene)
    for img in of_type(all_, "image"):
        only = [e for e in all_ if e["type"] != "image" or e["id"] == img["id"]]
        across = across_image(only)
        assert all(d < 200.0 for d in across), across


def test_notes_pushed_below_their_field_reach_it_without_crossing_other_notes() -> None:
    shot = quotation()
    names = ["x_a", "x_b", "x_c", "x_d"]
    for i, n in enumerate(names):
        shot.map.append(el("field", n, n, 900, 400 + i * 30, 200, 24))
    notes = [
        {"anchor": f"field:{n}", "lines": [f"{n} first line", "second line", "third line"]}
        for n in names
    ]
    scene = new_scene()
    report = build(scene, plan(_one_screen(notes)), {"a": shot})
    all_ = live(scene)
    arrows = of_type(all_, "arrow")
    for a in arrows:
        pts = points(a)
        own = a["startBinding"]["elementId"]
        for t in of_type(all_, "text"):
            if t["id"] == own:
                continue
            for p, q in itertools.pairwise(pts):
                for i in range(1, 50):
                    f = i / 50.0
                    x, y = p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f
                    hit = (
                        t["x"] + 2.0 < x < t["x"] + t["width"] - 2.0
                        and t["y"] + 2.0 < y < t["y"] + t["height"] - 2.0
                    )
                    assert not hit, f"an arrow runs through {t['text']}"
    assert crossing_arrows([points(a) for a in arrows]) == [], "arrows cross"
    assert report.warnings == []


def test_crossing_arrows_are_found() -> None:
    a = [(0.0, 0.0), (100.0, 100.0)]
    b = [(0.0, 100.0), (100.0, 0.0)]
    c = [(200.0, 0.0), (300.0, 0.0)]
    assert crossing_arrows([a, b]) == [(0, 1)]
    assert crossing_arrows([a, c]) == []


def _hits_rect(pts: list, r: dict, inset: float) -> bool:
    for p, q in itertools.pairwise(pts):
        for i in range(1, 50):
            f = i / 50.0
            x, y = p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f
            if (
                r["x"] + inset < x < r["x"] + r["width"] - inset
                and r["y"] + inset < y < r["y"] + r["height"] - inset
            ):
                return True
    return False


def tangles(all_: list) -> list[str]:
    """Every arrow through a text it does not start from, and every pair of crossing
    arrows, on the canvas."""
    arrows = [(a, points(a)) for a in of_type(all_, "arrow")]
    found = []
    for a, pts in arrows:
        own = (a.get("startBinding") or {}).get("elementId")
        for t in of_type(all_, "text"):
            if t["id"] != own and _hits_rect(pts, t, 3.0):
                found.append(f"through {t['text']}")
    found.extend(f"arrows {i} and {j} cross" for i, j in crossing_arrows([p for _, p in arrows]))
    return found


def _image_xs_line_up(all_: list) -> bool:
    xs = [e["x"] for e in of_type(all_, "image")]
    return all(abs(a - b) < 0.5 for a, b in itertools.pairwise(xs))


def test_a_link_takes_the_side_where_it_crosses_no_note() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {"name": "one", "page": "/odoo/sales/1"},
                        {
                            "name": "two",
                            "page": "/odoo/sales/1",
                            "notes": [
                                {
                                    "anchor": "field:validity_date",
                                    "lines": ["Expiration: a note level with the field"],
                                }
                            ],
                        },
                    ],
                }
            ],
            links=[
                {
                    "from": "one",
                    "from_anchor": "action_confirm",
                    "to": "two",
                    "to_anchor": "field:validity_date",
                }
            ],
        )
    )
    scene = new_scene()
    build(scene, p, shots("one", "two"))
    all_ = live(scene)
    note = find_text(all_, "Expiration: a note")
    for a in of_type(all_, "arrow"):
        if a.get("startBinding") is None:
            assert not _hits_rect(points(a), note, 0.0), "the link runs through the note"


def test_how_it_is_built_stays_out_of_the_drawing() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "text": ["Automation rule on sale.order when it is confirmed"],
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/1",
                            "notes": [
                                {"lines": ["A server action posts the message"]},
                                {"lines": ["Works on Odoo Online"]},
                                {"lines": ["Blocked until the manager approves"]},
                            ],
                        }
                    ],
                }
            ]
        )
    )
    w = "\n".join(build(new_scene(), p, shots("a")).warnings)
    for words in ("Automation rule", "server action", "Odoo Online"):
        assert words in w
    assert "Blocked until" not in w


def test_stacked_screens_line_up_and_links_keep_clear_of_notes() -> None:
    def shot():
        s = quotation()
        s.map.append(el("field", "x_right", "R", 1000, 300, 200, 24))
        return s

    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {"name": "one", "page": "/odoo/sales/1"},
                        {
                            "name": "two",
                            "page": "/odoo/sales/1",
                            "notes": [
                                {
                                    "anchor": "field:validity_date",
                                    "lines": ["Expiration: a long note on the left side"],
                                },
                                {"anchor": "field:x_right", "lines": ["A note on the right side"]},
                            ],
                        },
                        {"name": "three", "page": "/odoo/sales/1"},
                    ],
                }
            ],
            links=[
                {
                    "from": "two",
                    "from_anchor": "action_confirm",
                    "to": "three",
                    "to_anchor": "field:validity_date",
                },
                {
                    "from": "one",
                    "from_anchor": "action_confirm",
                    "to": "two",
                    "to_anchor": "field:validity_date",
                },
            ],
        )
    )
    scene = new_scene()
    report = build(scene, p, {n: shot() for n in ("one", "two", "three")})
    all_ = live(scene)
    assert _image_xs_line_up(all_)
    assert tangles(all_) == []
    assert report.warnings == []


def test_screens_of_different_sections_line_up_too() -> None:
    p = plan(
        base(
            sections=[
                {"title": "A", "screens": [{"name": "one", "page": "/odoo/sales/1"}]},
                {
                    "title": "B",
                    "screens": [
                        {
                            "name": "two",
                            "page": "/odoo/sales/1",
                            "notes": [
                                {
                                    "anchor": "field:validity_date",
                                    "lines": ["Expiration: a long note on the left side"],
                                }
                            ],
                        }
                    ],
                },
            ],
            links=[
                {
                    "from": "one",
                    "from_anchor": "action_confirm",
                    "to": "two",
                    "to_anchor": "field:validity_date",
                }
            ],
        )
    )
    scene = new_scene()
    build(scene, p, shots("one", "two"))
    all_ = live(scene)
    assert _image_xs_line_up(all_)
    assert tangles(all_) == []


def test_a_link_between_screens_side_by_side_keeps_clear_of_notes_in_the_gap() -> None:
    def shot():
        s = quotation()
        s.map.append(el("field", "x_right", "R", 1200, 300, 200, 24))
        return s

    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "horizontal": True,
                    "screens": [
                        {
                            "name": "one",
                            "page": "/odoo/sales/1",
                            "notes": [{"anchor": "field:x_right", "lines": ["A note in the gap"]}],
                        },
                        {"name": "two", "page": "/odoo/sales/1"},
                    ],
                }
            ],
            links=[
                {
                    "from": "one",
                    "from_anchor": "field:x_right",
                    "to": "two",
                    "to_anchor": "field:validity_date",
                }
            ],
        )
    )
    scene = new_scene()
    build(scene, p, {"one": shot(), "two": shot()})
    assert tangles(live(scene)) == []


def test_comparisons_with_numbers_are_put_in_words_and_impossible_sides_dropped() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "text": ["Orders with Total > 5,000 need approval"],
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/1",
                            "model": "sale.order",
                            "notes": [
                                {
                                    "anchor": "field:validity_date",
                                    "side": "top",
                                    "lines": [
                                        "blocked if a discount >= 15%",
                                        "reminder when < 3 days left",
                                        "only if Total <= 100",
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
            tests=["Order of 6,000 (Total > 5,000) -> needs approval"],
        )
    )
    heal(p)
    s = p.sections[0]
    assert s.text[0] == "Orders with Total above 5,000 need approval"
    n = s.screens[0].notes[0]
    assert n.side is None
    assert n.lines == [
        "blocked if a discount at least 15%",
        "reminder when below 3 days left",
        "only if Total at most 100",
    ]
    assert p.tests[0] == "Order of 6,000 (Total above 5,000) -> needs approval"
    validate(p)


def test_a_menu_path_is_plain_words_but_a_comparison_of_names_is_not() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "text": [
                        "Managers come from Employees > Departments",
                        "shown if qty_invoiced > qty_received",
                    ],
                }
            ]
        )
    )
    w = "\n".join(build(new_scene(), p, {}).warnings)
    assert "Employees > Departments" not in w
    assert "qty_invoiced > qty_received" in w


def test_a_link_to_something_not_on_its_screen_goes_to_the_screen_and_is_reported() -> None:
    p = plan(
        base(
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {"name": "a", "page": "/odoo/sales/1", "model": "sale.order"},
                        {"name": "b", "page": "/odoo/sales/1", "model": "sale.order"},
                    ],
                }
            ],
            links=[
                {
                    "from": "a",
                    "to": "b",
                    "from_anchor": "button:action_confirm",
                    "to_anchor": "activity:Approve it",
                }
            ],
        )
    )
    report = build(new_scene(), p, shots("a", "b"))
    assert any("activity:Approve it" in w for w in report.warnings)


def test_healing_keeps_everything_else_of_the_plan() -> None:
    p = sample()
    before = p.model_dump()
    heal(p)
    assert p.model_dump() == before
    f = p.sections[1].screens[0].new_fields[0]
    assert (f.technical, f.near) == ("x_delivery_deadline", "validity_date")


def _sale_screen(**screen) -> dict:
    return base(
        sections=[
            {
                "title": "R",
                "screens": [
                    {"name": "a", "page": "/odoo/sales/1", "model": "sale.order", **screen}
                ],
            }
        ]
    )


def test_a_new_field_in_a_new_tab_is_prototyped_in_that_tab() -> None:
    p = plan(
        _sale_screen(
            new_fields=[
                {
                    "tab": "Approval",
                    "label": "Approved By",
                    "technical": "x_approved_by",
                    "type": "many2one (res.users)",
                }
            ]
        )
    )
    auto_prototype(p)
    assert p.prototype is not None
    f = p.prototype.fields[0]
    assert (f.tab, f.after) == ("Approval", None)
    validate(p)


def test_a_pop_ups_field_already_prototyped_on_its_own_model_is_not_copied_onto_the_screen() -> (
    None
):
    p = plan(
        base(
            prototype={
                "models": [{"model": "x_reject_wizard", "label": "Reject"}],
                "fields": [
                    {
                        "model": "x_reject_wizard",
                        "name": "x_reason",
                        "label": "Reason",
                        "type": "text",
                    }
                ],
            },
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/purchase/5",
                            "model": "purchase.order",
                            "scenario": {"open_form": "x_reject_wizard"},
                            "new_fields": [
                                {
                                    "near": "x_reason",
                                    "label": "Reason",
                                    "technical": "x_reason",
                                    "type": "text",
                                }
                            ],
                        }
                    ],
                }
            ],
        )
    )
    auto_prototype(p)
    assert p.prototype is not None
    assert [f.model for f in p.prototype.fields] == ["x_reject_wizard"]


def test_a_new_models_name_field_is_not_made_twice() -> None:
    p = plan(
        base(
            prototype={
                "models": [{"model": "x_reject_wizard", "label": "Reject"}],
                "fields": [
                    {"model": "x_reject_wizard", "name": "x_name", "label": "Name", "type": "char"},
                    {
                        "model": "x_reject_wizard",
                        "name": "x_reason",
                        "label": "Reason",
                        "type": "text",
                    },
                ],
            },
            sections=[{"title": "R", "screens": [{"name": "a", "page": "/odoo/purchase/5"}]}],
        )
    )
    heal(p)
    assert p.prototype is not None
    assert [f.name for f in p.prototype.fields] == ["x_reason"]


def test_a_line_field_declared_on_its_model_is_not_copied_onto_the_orders_form() -> None:
    p = plan(
        base(
            prototype={
                "fields": [
                    {
                        "model": "sale.order.line",
                        "name": "x_disc_1",
                        "label": "Disc 1",
                        "type": "float",
                        "list_after": "price_unit",
                    }
                ]
            },
            sections=[
                {
                    "title": "R",
                    "screens": [
                        {
                            "name": "a",
                            "page": "/odoo/sales/2",
                            "model": "sale.order",
                            "new_fields": [
                                {
                                    "near": "price_unit",
                                    "label": "Disc 1",
                                    "technical": "x_disc_1",
                                    "type": "float",
                                }
                            ],
                        },
                        {
                            "name": "b",
                            "page": "/odoo/inventory/2",
                            "model": "stock.picking",
                            "new_fields": [
                                {
                                    "near": "quantity",
                                    "label": "On Hand",
                                    "technical": "x_on_hand",
                                    "type": "float on stock.move",
                                }
                            ],
                        },
                    ],
                }
            ],
        )
    )
    auto_prototype(p)
    assert p.prototype is not None
    fields = p.prototype.fields
    assert [(f.model, f.name, f.relation) for f in fields] == [
        ("sale.order.line", "x_disc_1", None),
        ("stock.move", "x_on_hand", None),
    ]
    assert (fields[1].list_after, fields[1].after) == ("quantity", None)


def test_a_new_model_with_amounts_gets_its_currency() -> None:
    p = plan(
        base(
            prototype={
                "models": [{"model": "x_advance", "label": "Advance"}],
                "fields": [
                    {
                        "model": "x_advance",
                        "name": "x_amount",
                        "label": "Amount",
                        "type": "monetary",
                    }
                ],
            },
            sections=[{"title": "R", "screens": [{"name": "a", "page": "model:x_advance"}]}],
        )
    )
    heal(p)
    assert p.prototype is not None
    assert any(
        f.model == "x_advance"
        and f.name == "x_currency_id"
        and f.field_type == "many2one"
        and f.relation == "res.currency"
        for f in p.prototype.fields
    )


def test_a_new_fields_unknown_place_is_dropped_not_refused() -> None:
    p = plan(
        _sale_screen(
            new_fields=[
                {
                    "near": "partner_id",
                    "label": "X",
                    "technical": "x_x",
                    "type": "char",
                    "place": "left",
                }
            ]
        )
    )
    heal(p)
    validate(p)


def test_healing_rewords_prose_but_never_anchors_pages_or_scenario_values() -> None:
    p = plan(
        _sale_screen(
            scenario={
                "steps": [{"do": "write", "values": {"note": "Total > 5,000"}}],
                "popup": {"title": "Limit", "message": "Amount > 5,000 needs approval"},
            },
            notes=[{"anchor": "text:Total > 5,000", "lines": ["blocked when Total > 5,000"]}],
        )
    )
    heal(p)
    screen = p.sections[0].screens[0]
    assert screen.notes[0].lines[0] == "blocked when Total above 5,000"
    assert screen.notes[0].anchor == "text:Total > 5,000"
    assert screen.scenario is not None
    assert screen.scenario.steps[0].root.values["note"] == "Total > 5,000"
    assert screen.scenario.popup is not None
    assert screen.scenario.popup.message == "Amount > 5,000 needs approval"


def test_two_fields_in_one_row_get_their_notes_on_opposite_sides() -> None:
    shot = quotation()
    shot.map.append(el("field", "start", "x", 200, 500, 150, 24))
    shot.map.append(el("field", "end", "x", 500, 500, 150, 24))
    notes = [{"lines": [f"about {n}"], "anchor": f"field:{n}"} for n in ("start", "end")]
    scene = new_scene()
    report = build(scene, plan(_one_screen(notes)), {"a": shot})
    assert report.warnings == []
    all_ = live(scene)
    image = of_type(all_, "image")[0]
    assert find_text(all_, "about start")["x"] < image["x"]
    assert find_text(all_, "about end")["x"] > image["x"]


def test_a_field_named_like_one_of_a_new_model_is_still_made_on_the_existing_document() -> None:
    """Else the invoice's own "Loan" would never be on its picture."""
    p = plan(
        _one_screen(
            [],
            model="account.move",
            new_fields=[
                {
                    "near": "ref",
                    "label": "Loan",
                    "technical": "loan_id",
                    "type": "many2one (equipment.loan)",
                }
            ],
        )
        | {
            "prototype": {
                "models": [
                    {"model": "x_loan", "label": "Loan", "technical": "equipment.loan"},
                    {"model": "x_return", "label": "Return"},
                ],
                "fields": [
                    {
                        "model": "x_return",
                        "name": "x_loan_id",
                        "label": "Loan",
                        "type": "many2one",
                        "relation": "x_loan",
                    }
                ],
            }
        }
    )
    auto_prototype(p)
    assert p.prototype is not None
    made = [(f.model, f.relation) for f in p.prototype.fields if f.name == "x_loan_id"]
    assert made == [("x_return", "x_loan"), ("account.move", "x_loan")]


def test_columns_copied_from_the_same_table_share_one_note() -> None:
    shot = quotation()
    fields = []
    for n, (name, kind) in enumerate((("unit", "char"), ("rate", "float"))):
        shot.map.append(el("column", f"x_{name}", name.title(), 300 + 100 * n, 500, 100, 30))
        fields.append(
            {
                "label": name.title(),
                "technical": f"x_{name}",
                "type": f"{kind} on x_line",
                "extra": "Auto fill from [Loan Line]",
            }
        )
    scene = new_scene()
    build(scene, plan(_one_screen([], new_fields=fields)), {"a": shot})
    assert '[New] "Unit", "Rate"\n- Auto fill from [Loan Line]' in texts(scene)
