"""Large real-looking plans, recorded with the Rust app. It refuses the same wrong ones; the
layout is Obis's own, so only what must hold for any drawing is checked."""

import json
from pathlib import Path
from typing import Any

import pytest
from plan_helpers import EMPTY, live, of_type, png

from obis.excalidraw import Scene
from obis.mcp.errors import ToolError, error_text
from obis.mcp.plan import ShotData, SpecPlan, build, heal
from obis.mcp.shots import Element, PopupFailed

GOLDEN = Path(__file__).parents[1] / "fixtures" / "plan_golden"


def shots_of(raw: dict[str, Any]) -> dict[str, ShotData]:
    return {
        name: ShotData(
            path=f"screenshots/{name}.png",
            png=png(s["w"], s["h"]),
            map=[Element.from_json(e) for e in s["map"]],
            problems=[PopupFailed("p", "x")] if s.get("popup_failed") else [],
        )
        for name, s in raw.items()
    }


def run(case: dict[str, Any]) -> dict[str, Any]:
    plan = SpecPlan.model_validate(case["plan"])
    heal(plan)
    scene = Scene.parse(EMPTY)
    try:
        report = build(scene, plan, shots_of(case["shots"]))
    except ToolError as e:
        return {"ok": False, "error": error_text(e)}
    return {
        "ok": True,
        "elements": report.elements,
        "warnings": report.warnings,
        "scene": json.loads(scene.to_json()),
    }


@pytest.mark.parametrize("name", ["missing", "duplicate"])
def test_a_wrong_plan_is_refused_like_the_rust_app_does(name: str) -> None:
    case = json.loads((GOLDEN / f"{name}.input.json").read_text())
    refused = json.loads((GOLDEN / f"{name}.rust.json").read_text())
    got = run(case)
    assert got["ok"] is refused["ok"] is False
    # The answer may say more than the Rust app's, e.g. which page to use instead.
    assert got["error"].startswith(refused["error"].removesuffix(")."))


@pytest.fixture(params=["big", "rich", "crowded"])
def drawing(request: pytest.FixtureRequest) -> Scene:
    case = json.loads((GOLDEN / f"{request.param}.input.json").read_text())
    return Scene.parse(json.dumps(run(case)["scene"]))


def test_no_text_of_a_large_plan_overlaps_anything(drawing: Scene) -> None:
    for e in live(drawing):
        if e["type"] == "text" and e.get("containerId") is None:
            assert drawing.overlapping(e["id"]) == [], e["text"]


def test_every_arrow_of_a_large_plan_is_attached_at_both_ends(drawing: Scene) -> None:
    arrows = of_type(live(drawing), "arrow")
    assert arrows
    ids = {e["id"] for e in live(drawing)}
    for arrow in arrows:
        assert arrow["startBinding"]["elementId"] in ids
        assert arrow["endBinding"]["elementId"] in ids
