"""The Odoo knowledge graph: building it from a source tree and reading it."""

import os
import threading
from pathlib import Path
from typing import Any

import pytest

from odoo_ai.mcp import graph
from odoo_ai.mcp.errors import ToolError


def sample() -> dict[str, Any]:
    return {
        "models": {
            "stock.picking": {
                "modules": ["stock", "stock_delivery", "stock_picking_batch"],
                "fields": {
                    "state": [
                        {
                            "type": "selection",
                            "choices": ["draft", "assigned", "done"],
                            "module": "stock",
                            "compute": True,
                        }
                    ],
                    "partner_id": [
                        {
                            "type": "many2one",
                            "relation": "res.partner",
                            "string": "Contact",
                            "module": "stock",
                            "choices": [],
                        }
                    ],
                    "carrier_id": [
                        {
                            "type": "many2one",
                            "relation": "delivery.carrier",
                            "module": "stock_delivery",
                            "choices": [],
                        }
                    ],
                },
                "methods": {
                    "button_validate": ["stock", "stock_delivery", "stock_picking_batch"],
                    "_compute_state": ["stock", "x"],
                },
                "views": [
                    {
                        "id": "stock.view_picking_form",
                        "module": "stock",
                        "type": "form",
                        "fields": ["state"],
                        "buttons": [["button_validate", "Validate"], ["action_cancel", "Cancel"]],
                    }
                ],
            }
        },
        "uses": {
            "button_validate": [
                "stock_picking_batch: stock.picking.batch.action_done",
                "stock: view stock.view_picking_form",
            ]
        },
    }


def test_a_model_in_a_few_lines() -> None:
    t = graph.model_text(sample(), "stock.picking", [])
    assert "- stock_delivery: carrier_id" in t, t
    assert "Statuses (state): draft, assigned, done" in t
    assert 'button_validate "Validate"' in t
    assert "button_validate (3)" in t, "busy methods listed"
    assert "_compute_state" not in t, "computes are noise"


def test_details_of_a_field() -> None:
    t = graph.model_text(sample(), "stock.picking", ["partner_id", "nope"])
    assert 'partner_id: many2one (res.partner) "Contact" — added by stock' in t, t
    assert "nope: not a field" in t


def test_where_a_method_is_overridden_and_used() -> None:
    t = graph.uses_text(sample(), "button_validate", "stock.picking")
    assert "overridden in: stock, stock_delivery, stock_picking_batch" in t, t
    assert "stock_picking_batch: stock.picking.batch.action_done" in t
    with pytest.raises(ToolError):
        graph.uses_text(sample(), "unknown_thing", None)


def test_an_unknown_model_suggests_close_ones() -> None:
    with pytest.raises(ToolError) as error:
        graph.model_text(sample(), "picking", [])
    assert str(error.value) == (
        'There is no model picking in this Odoo version. Close: ["stock.picking"]'
    )


def module(root: Path, name: str, model: str) -> None:
    """A module folder `root/<name>` defining model `model` with one field."""
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "__manifest__.py").write_text("{'name': 'x'}")
    (folder / "models.py").write_text(
        "from odoo import fields, models\n\n"
        f"class M(models.Model):\n    _name = '{model}'\n    title = fields.Char()\n"
    )


def models(path: Path) -> list[str]:
    return sorted(graph.load(path)["models"])


def test_concurrent_builds_each_get_their_graph(tmp_path: Path) -> None:
    source = tmp_path / "community"
    module(source, "sale", "sale.order")
    outs = [tmp_path / f"v{i}" for i in range(32)]
    errors: list[BaseException] = []

    def build(out: Path) -> None:
        try:
            graph.ensure(out, [source])
        except BaseException as error:
            errors.append(error)

    threads = []
    for out in outs:
        out.mkdir()
        threads.append(threading.Thread(target=build, args=(out,)))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    for out in outs:
        assert models(graph.path_for(out)) == ["sale.order"]


def test_the_graph_is_rebuilt_when_its_sources_change(tmp_path: Path) -> None:
    community, enterprise = tmp_path / "community", tmp_path / "enterprise"
    module(community, "sale", "sale.order")
    module(enterprise, "helpdesk", "helpdesk.ticket")
    out = tmp_path / "19.0"
    out.mkdir()

    path = graph.ensure(out, [community])
    assert models(path) == ["sale.order"]

    # Enterprise arrives.
    path = graph.ensure(out, [community, enterprise])
    assert models(path) == ["helpdesk.ticket", "sale.order"]


def test_without_sources_the_graph_must_already_be_there(tmp_path: Path) -> None:
    with pytest.raises(ToolError) as error:
        graph.ensure(tmp_path, [])
    assert str(error.value) == "The Odoo source of this version is not on this computer."


def test_the_cache_reads_a_graph_again_only_when_it_changed(tmp_path: Path) -> None:
    path = tmp_path / "graph.json"
    path.write_text('{"models": {}}')
    cache = graph.Cache()
    first = cache.get(path)
    assert cache.get(path) is first
    path.write_text('{"models": {"a": {}}}')
    os.utime(path, ns=(1, 1))
    assert cache.get(path) == {"models": {"a": {}}}
