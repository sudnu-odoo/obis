"""Prototypes made for real on a local Odoo: run with `-m live`, given the app's runtime
folder in OBIS_RUNTIME_DIR and a database of it in OBIS_DATABASE."""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from obis.mcp.server import SCENE_FILE, DiagramServer, mcp_server
from obis.runtime.runtime import Runtime

pytestmark = pytest.mark.live


async def build_live(tmp_path: Path, plan: dict[str, Any]) -> tuple[str, bool, Path]:
    root, database = os.environ.get("OBIS_RUNTIME_DIR"), os.environ.get("OBIS_DATABASE")
    if not root or not database:
        pytest.skip("set OBIS_RUNTIME_DIR and OBIS_DATABASE")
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


async def test_real_odoo_a_field_near_one_sharing_its_row_gets_its_own_labelled_row(
    tmp_path: Path,
) -> None:
    plan = {
        "title": "T",
        "need": "N",
        "version": "20.0",
        "sections": [
            {
                "title": "R",
                "screens": [
                    {"name": "company", "page": "/odoo/companies/1", "model": "res.company",
                     "new_fields": [{"near": "vat", "label": "Short Code",
                                     "technical": "x_short_code", "type": "char"}]},
                ],
            }
        ],
    }  # fmt: skip
    answer, refused, folder = await build_live(tmp_path, plan)
    assert not refused, answer
    found = json.loads(saved_map(folder, "company"))
    [label] = [e for e in found if (e["kind"], e["name"]) == ("label", "x_short_code")]
    [tax] = [e for e in found if (e["kind"], e["name"]) == ("label", "vat")]
    assert label["x"] == tax["x"] and label["y"] > tax["y"]


async def test_real_odoo_new_forms_have_tabs_lines_and_buttons_per_status(
    tmp_path: Path,
) -> None:
    plan = {
        "title": "T",
        "need": "N",
        "version": "19.0",
        "modules": ["purchase"],
        "prototype": {
            "models": [
                {"model": "x_contract", "label": "Contracts", "menu": "Projects > Contracts",
                 "samples": [{"x_name": "C1", "x_state": "Draft",
                              "x_line_ids": [{"x_name": "Digging", "x_volume": 100}]},
                             {"x_name": "C2", "x_state": "Done"}]},
                {"model": "x_contract_line", "label": "Lines"},
            ],
            "fields": [
                {"model": "x_contract", "name": "x_state", "label": "Status",
                 "type": "selection", "selection": ["Draft", "Done"]},
                {"model": "x_contract", "name": "x_dp", "label": "DP", "type": "float",
                 "tab": "Down Payment"},
                {"model": "x_contract", "name": "x_line_ids", "label": "Lines",
                 "type": "one2many", "relation": "x_contract_line", "tab": "Work"},
                {"model": "x_contract_line", "name": "x_volume", "label": "Volume",
                 "type": "float"},
            ],
        },
        "sections": [
            {
                "title": "R",
                "screens": [
                    {"name": "draft", "page": "model:x_contract/1", "model": "x_contract",
                     "new_buttons": [{"label": "Submit", "states": ["Draft"]}],
                     "notes": [{"anchor": "column:x_volume", "lines": ["typed on site"]}]},
                    {"name": "done", "page": "model:x_contract/2", "model": "x_contract"},
                    {"name": "order", "page": "/odoo/purchase/1", "model": "purchase.order",
                     "new_fields": [{"tab": "Contracts", "label": "Contracts",
                                     "technical": "contract_ids",
                                     "type": "one2many (x_contract)"}]},
                ],
            }
        ],
    }  # fmt: skip
    answer, refused, folder = await build_live(tmp_path, plan)
    assert not refused, answer
    draft = saved_map(folder, "draft")
    for shown in ("Down Payment", "Submit"):
        assert shown in draft, answer
    work = saved_map(folder, "draft_work")
    assert "Digging" in work, "the lines are on their own tab's picture"
    assert "Submit" not in work, "only the tab is on it"
    assert "Submit" not in saved_map(folder, "done"), answer
    assert "x_contract_ids" in saved_map(folder, "order"), answer


async def test_real_odoo_keeps_the_prices_of_an_example_order(tmp_path: Path) -> None:
    line = {"product_id": 3, "name": "Digging", "product_qty": 50, "price_unit": 1234}
    steps = [
        {"do": "write", "values": {"order_line": [[5, 0, 0], [0, 0, line]]}},
        {"do": "call", "method": "button_confirm"},
    ]
    plan = {
        "title": "T",
        "need": "N",
        "version": "19.0",
        "modules": ["purchase"],
        "sections": [
            {
                "title": "R",
                "screens": [
                    {"name": "order", "page": "/odoo/purchase/3", "model": "purchase.order",
                     "scenario": {"steps": steps}},
                ],
            }
        ],
    }  # fmt: skip
    answer, refused, folder = await build_live(tmp_path, plan)
    assert not refused, answer
    assert "replaced the prices" not in answer
    assert "1,234.00" in saved_map(folder, "order"), answer
