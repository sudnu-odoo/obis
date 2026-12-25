"""What the drawing forgot of the request, and pictures that contradict their words."""

from obis.mcp.plan import ShotData, SpecPlan, contradictions, forgotten
from obis.mcp.shots import Element, Kind


def plan(*screens: dict, **more: object) -> SpecPlan:
    return SpecPlan.model_validate(
        {
            "title": "Loans",
            "need": "Lend equipment",
            "version": "19.0",
            "sections": [{"title": "Lend", "screens": list(screens)}],
            **more,
        }
    )


def form(**more: object) -> dict:
    return {"name": "loan", "page": "/odoo/loans/1", **more}


def seen(*elements: tuple[Kind, str, str], png: bytes = b"1") -> ShotData:
    return ShotData("x.png", png, [Element(k, n, t, 0, 0, 10, 10) for k, n, t in elements])


def test_a_point_without_a_place_is_told() -> None:
    p = plan(
        form(),
        asked=[
            {"point": "due date", "where": "loan"},
            {"point": "late return", "where": "loan, late_form"},
            {"point": "try it", "where": "tests"},
            {"point": "which unit", "where": "chat"},
        ],
    )
    told = forgotten(p, {}, [], "")
    assert len(told) == 2
    assert '"late_form"' in told[0] and '"tests"' in told[1]


def test_a_long_request_needs_its_list_of_points() -> None:
    assert "`asked` is missing" in forgotten(plan(form()), {}, [], "long " * 100)[0]
    assert forgotten(plan(form()), {}, [], "short") == []


def test_words_the_request_gives_must_be_seen_somewhere() -> None:
    p = plan(form(), asked=[{"point": "all", "where": "loan"}])
    request = 'Show "Already lent" and "Return first"; see <div class="modal-lg">.'
    shots = {"loan": seen((Kind.DIALOG, "dialog", "Already lent!"))}
    [told] = forgotten(p, shots, ["A note"], request)
    assert '"Return first"' in told
    assert "Already lent" not in told and "modal-lg" not in told


def test_a_picture_in_another_status_than_its_title_is_told() -> None:
    bar = (
        (Kind.STATUSBAR, "statusbar", "Draft"),
        (Kind.STATUS, "draft", "Draft"),
        (Kind.STATUS, "done", "Done"),
    )
    [told] = contradictions(plan(form(condition="IF THE LOAN IS DONE")), {"loan": seen(*bar)})
    assert "Done" in told and "Draft" in told
    assert contradictions(plan(form(condition="IF IT IS DRAFT")), {"loan": seen(*bar)}) == []


def test_the_same_picture_told_as_two_moments_is_told() -> None:
    p = plan(form(caption="Before"), form(name="after", caption="After"))
    [told] = contradictions(p, {"loan": seen(), "after": seen()})
    assert "same picture" in told
    assert contradictions(p, {"loan": seen(), "after": seen(png=b"2")}) == []


def test_an_empty_new_column_and_a_hidden_thing_still_seen_are_told() -> None:
    field = {"near": "name", "label": "Unit", "technical": "x_unit", "type": "char"}
    note = {"lines": ["Hidden"], "anchor": "button:lend"}
    shot = seen((Kind.CELL, "x_unit", ""), (Kind.CELL, "x_unit", ""), (Kind.BUTTON, "lend", "Lend"))
    told = contradictions(plan(form(new_fields=[field], notes=[note])), {"loan": shot})
    assert len(told) == 2
