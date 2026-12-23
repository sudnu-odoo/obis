"""Prototypes made for real on a local Odoo: run with `-m live`, given the app's runtime
folder in ODOO_AI_RUNTIME_DIR and a database of it in ODOO_AI_DATABASE."""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from odoo_ai.mcp.server import SCENE_FILE, DiagramServer, mcp_server
from odoo_ai.runtime.runtime import Runtime

pytestmark = pytest.mark.live


async def build_live(tmp_path: Path, plan: dict[str, Any]) -> tuple[str, bool, Path]:
    root, database = os.environ.get("ODOO_AI_RUNTIME_DIR"), os.environ.get("ODOO_AI_DATABASE")
    if not root or not database:
        pytest.skip("set ODOO_AI_RUNTIME_DIR and ODOO_AI_DATABASE")
    (tmp_path / SCENE_FILE).write_text('{"type":"excalidraw","elements":[],"files":{}}')
    (tmp_path / "odoo.json").write_text(json.dumps({"database": database}))
    async with Client(mcp_server(DiagramServer(tmp_path, Runtime(Path(root))))) as client:
        result = await client.call_tool("spec_build", plan, read_timeout_seconds=1800)
    answer = "".join(c.text for c in result.content if c.type == "text")
    return answer, bool(result.is_error), tmp_path / "screenshots"


def saved_map(folder: Path, name: str) -> str:
    path = folder / f"{name}.json"
    return path.read_text() if path.exists() else ""


async def test_real_odoo_prototype_shows_new_tabs_setting_fields_and_main_form_fields(
    tmp_path: Path,
) -> None:
    plan = {
        "title": "T",
        "need": "N",
        "version": "19.0",
        "modules": ["sale_management", "purchase"],
        "sections": [
            {
                "title": "R",
                "screens": [
                    {
                        "name": "quote",
                        "page": "/odoo/sales/2",
                        "model": "sale.order",
                        "new_fields": [
                            {"tab": "Approval", "label": "Approved By",
                             "technical": "x_approved_by", "type": "many2one (res.users)"},
                            {"tab": "Approval", "label": "Approved On",
                             "technical": "x_approved_on", "type": "date"},
                        ],
                    },
                    {
                        "name": "lines",
                        "page": "/odoo/sales/2",
                        "model": "sale.order",
                        "notes": [{"anchor": "column:discount",
                                   "lines": ["above 15% needs approval"]}],
                    },
                    {
                        "name": "contact",
                        "page": "/odoo/contacts/10",
                        "model": "res.partner",
                        "new_fields": [{"near": "credit_limit", "label": "Credit Hold",
                                        "technical": "x_credit_hold", "type": "boolean"}],
                    },
                    {
                        "name": "settings",
                        "page": "/odoo/action-purchase.action_purchase_configuration",
                        "model": "res.config.settings",
                        "new_fields": [{"near": "po_double_validation_amount",
                                        "label": "Finance Approver",
                                        "technical": "x_finance_approver",
                                        "type": "many2one (res.users)"}],
                    },
                ],
            }
        ],
    }  # fmt: skip
    answer, _, folder = await build_live(tmp_path, plan)
    assert "x_finance_approver" in saved_map(folder, "settings"), answer
    for name in ("x_approved_by", "x_approved_on"):
        assert name in saved_map(folder, "quote"), answer
    assert '"discount"' in saved_map(folder, "lines"), answer
    assert "x_credit_hold" in saved_map(folder, "contact"), answer


async def test_real_odoo_prototype_adds_line_columns_and_amounts_on_new_models(
    tmp_path: Path,
) -> None:
    plan = {
        "title": "T",
        "need": "N",
        "version": "19.0",
        "modules": ["sale_management", "stock"],
        "prototype": {
            "models": [{"model": "x_advance", "label": "Advance",
                        "samples": [{"x_name": "ADV/1", "x_amount": 500}]}],
            "fields": [{"model": "x_advance", "name": "x_amount", "label": "Amount",
                        "type": "monetary"}],
        },
        "sections": [
            {
                "title": "R",
                "screens": [
                    {"name": "quote", "page": "/odoo/sales/2", "model": "sale.order",
                     "new_fields": [{"near": "price_unit", "label": "Disc 1",
                                     "technical": "x_disc_1", "type": "float on sale.order.line"}]},
                    {"name": "picking", "page": "/odoo/inventory/receipts/1",
                     "model": "stock.picking",
                     "new_fields": [{"near": "quantity", "label": "On Hand",
                                     "technical": "x_on_hand", "type": "float on stock.move"}]},
                    {"name": "advance", "page": "model:x_advance/1", "model": "x_advance"},
                ],
            }
        ],
    }  # fmt: skip
    answer, refused, folder = await build_live(tmp_path, plan)
    for shot, name in (("quote", "x_disc_1"), ("picking", "x_on_hand"), ("advance", "x_amount")):
        assert name in saved_map(folder, shot), answer
    assert not refused, answer
