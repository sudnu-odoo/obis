"""Shared builders for the spec-plan tests."""

import itertools
import json
from typing import Any

from odoo_ai.excalidraw import Scene
from odoo_ai.mcp.plan import ShotData, SpecPlan
from odoo_ai.mcp.shots import Element, Kind

EMPTY = (
    '{"type":"excalidraw","version":2,"source":"x","elements":[],'
    '"appState":{"viewBackgroundColor":"#ffffff"},"files":{}}'
)


def png(width: int, height: int) -> bytes:
    head = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
    return head + width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])


def el(kind: str, name: str, text: str, *box: float) -> Element:
    x, y, w, h = (float(v) for v in box)
    return Element(Kind(kind), name, text, x, y, w, h)


def quotation() -> ShotData:
    """A quotation form 1440x900: Expiration label and field, and a Confirm button."""
    return ShotData(
        path="screenshots/quotation.png",
        png=png(1440, 900),
        map=[
            el("label", "validity_date", "Expiration", 100, 300, 120, 24),
            el("field", "validity_date", "12/31/2026", 300, 300, 200, 24),
            el("button", "action_confirm", "Confirm", 40, 120, 90, 30),
            el("label", "x_delivery_deadline", "Delivery Deadline", 100, 340, 140, 24),
            el("field", "x_delivery_deadline", "12/20/2026", 300, 340, 200, 24),
        ],
    )


def shots(*names: str) -> dict[str, ShotData]:
    return {n: quotation() for n in names}


def plan(raw: dict[str, Any]) -> SpecPlan:
    return SpecPlan.model_validate(raw)


def base(**more: Any) -> dict[str, Any]:
    return {"title": "T", "need": "N", "version": "19.0", **more}


def sample() -> SpecPlan:
    return plan(
        {
            "title": "Delivery deadline on quotations",
            "need": "Sales want to promise a delivery date on each quotation.",
            "context": ["Customers ask for a date before they sign."],
            "version": "19.0",
            "modules": ["sale_management"],
            "sections": [
                {
                    "title": "Sales > Orders > Quotation",
                    "text": ["1. The salesperson fills the quotation", "2. Confirms it"],
                    "screens": [
                        {
                            "name": "today",
                            "page": "/odoo/sales/3",
                            "model": "sale.order",
                            "caption": "CURRENT",
                            "notes": [
                                {
                                    "lines": ["Confirm is allowed", "without a date"],
                                    "anchor": "button:action_confirm",
                                }
                            ],
                        }
                    ],
                },
                {
                    "title": "Quotation form",
                    "screens": [
                        {
                            "name": "expected",
                            "page": "/odoo/sales/3",
                            "model": "sale.order",
                            "new_fields": [
                                {
                                    "near": "validity_date",
                                    "label": "Delivery Deadline",
                                    "value": "12/20/2026",
                                    "technical": "x_delivery_deadline",
                                    "type": "date",
                                }
                            ],
                            "notes": [
                                {
                                    "lines": ["Blocked if the", "deadline is empty"],
                                    "anchor": "button:action_confirm",
                                },
                                {"lines": ["Copied to the delivery"]},
                            ],
                        }
                    ],
                },
            ],
            "links": [{"from": "today", "to": "expected", "label": "becomes"}],
            "tests": [
                "Salesperson: confirms without a deadline -> blocked",
                "Manager: sets a deadline -> confirmed",
            ],
        }
    )


def new_scene() -> Scene:
    return Scene.parse(EMPTY)


def live(scene: Scene) -> list[dict[str, Any]]:
    doc = json.loads(scene.to_json())
    return [e for e in doc["elements"] if e.get("isDeleted") is not True]


def texts(scene: Scene) -> list[str]:
    return [e["text"] for e in live(scene) if e["type"] == "text"]


def find_text(elements: list[dict[str, Any]], starts: str) -> dict[str, Any]:
    for e in elements:
        if e["type"] == "text" and e["text"].startswith(starts):
            return e
    raise AssertionError(f"no text starting with {starts}")


def of_type(elements: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [e for e in elements if e["type"] == kind]


def points(arrow: dict[str, Any]) -> list[tuple[float, float]]:
    return [(arrow["x"] + q[0], arrow["y"] + q[1]) for q in arrow["points"]]


def vertical_runs(elements: list[dict[str, Any]]) -> list[list[tuple[float, float, float]]]:
    """The vertical runs of every arrow, as (x, y_top, y_bottom)."""
    out = []
    for a in of_type(elements, "arrow"):
        pts = points(a)
        out.append(
            [
                (p[0], min(p[1], q[1]), max(p[1], q[1]))
                for p, q in itertools.pairwise(pts)
                if abs(p[0] - q[0]) < 0.5 and abs(p[1] - q[1]) > 1.0
            ]
        )
    return out


def across_image(elements: list[dict[str, Any]]) -> list[float]:
    """How far each arrow runs across the screenshot (canvas units)."""
    img = of_type(elements, "image")[0]
    x0, y0 = img["x"], img["y"]
    x1, y1 = x0 + img["width"], y0 + img["height"]
    out = []
    for a in of_type(elements, "arrow"):
        pts = points(a)
        total = 0.0
        for p, q in itertools.pairwise(pts):
            length = ((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2) ** 0.5
            count = 0
            for i in range(100):
                t = i / 100.0
                x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
                if x0 < x < x1 and y0 < y < y1:
                    count += 1
            total += count * length / 100.0
        out.append(total)
    return out
