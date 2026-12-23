"""The spec builder lays a plan out exactly as the Rust app did: the drawings under
tests/fixtures/plan_golden were made by it from the same input."""

import json
from pathlib import Path
from typing import Any

import pytest

from odoo_ai.excalidraw import Scene
from odoo_ai.mcp.errors import ToolError, error_text
from odoo_ai.mcp.plan import ShotData, SpecPlan, build, heal
from odoo_ai.mcp.shots import Element, PopupFailed

GOLDEN = Path(__file__).parents[1] / "fixtures" / "plan_golden"
EMPTY = (
    '{"type":"excalidraw","version":2,"source":"x","elements":[],'
    '"appState":{"viewBackgroundColor":"#ffffff"},"files":{}}'
)
RANDOM = {"seed", "versionNonce", "updated", "created", "lastRetrieved"}


def png(width: int, height: int) -> bytes:
    head = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
    return head + width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])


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


def normalized(result: dict[str, Any]) -> dict[str, Any]:
    if not result["ok"]:
        return result
    scene = result["scene"]
    names = {e["id"]: f"e{i}" for i, e in enumerate(scene["elements"])}
    files = [e["fileId"] for e in scene["elements"] if "fileId" in e]
    names.update({f: f"f{i}" for i, f in enumerate(files)})
    warnings = []
    for warning in result["warnings"]:
        renamed = warning
        for real, short in names.items():
            renamed = renamed.replace(real, short)
        warnings.append(renamed)
    return {**result, "warnings": warnings, "scene": _rename(scene, names)}


def _rename(node: Any, names: dict[str, str]) -> Any:
    if isinstance(node, dict):
        return {names.get(k, k): _rename(v, names) for k, v in node.items() if k not in RANDOM}
    if isinstance(node, list):
        return [_rename(v, names) for v in node]
    if isinstance(node, str):
        return names.get(node, node)
    return node


@pytest.mark.parametrize("name", ["big", "rich", "missing", "duplicate", "crowded"])
def test_the_layout_is_the_rust_one(name: str) -> None:
    case = json.loads((GOLDEN / f"{name}.input.json").read_text())
    expected = json.loads((GOLDEN / f"{name}.rust.json").read_text())
    if expected["ok"]:
        expected["scene"] = json.loads(expected.pop("scene_json"))
    assert normalized(run(case)) == normalized(expected)
