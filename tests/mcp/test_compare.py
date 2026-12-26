"""What differs between two versions, told from their knowledge graphs."""

from typing import Any

import pytest

from obis.mcp.compare import MAX_NAMES, compare_text
from obis.mcp.errors import ToolError


def model(module: str, fields: dict[str, dict[str, Any]], *buttons: list[str]) -> dict[str, Any]:
    view = {"id": "v", "module": module, "type": "form", "fields": [], "buttons": list(buttons)}
    return {
        "modules": [module],
        "fields": {name: [{"module": module, **field}] for name, field in fields.items()},
        "methods": {},
        "views": [view],
    }


STATUS = {"type": "selection", "string": "Status"}
OLD = {
    "uses": {},
    "models": {
        "sale.order": model(
            "sale",
            {
                "state": {**STATUS, "choices": ["draft", "done"]},
                "note": {"type": "text", "string": "Terms"},
                "policy": {**STATUS, "choices": ["a", "b"]},
            },
            ["action_done", "Lock"],
        ),
        "sale.old": model("sale", {}),
    },
}
NEW = {
    "uses": {},
    "models": {
        "sale.order": model(
            "sale",
            {
                "state": {**STATUS, "choices": ["draft", "sale"]},
                "note": {"type": "html", "string": "Terms"},
                "policy": STATUS,
                "tag_ids": {"type": "many2many", "relation": "sale.tag"},
            },
            ["action_lock", "Lock"],
        ),
        "sale.tag": model("sale", {}),
        "rental.order": model("rental", {}),
    },
}


def compare(module: str | None = None, *models: str) -> str:
    modules = [module] if module else []
    return compare_text(("16.0", OLD), ("20.0", NEW), modules, models)


def test_a_model_lists_new_gone_and_changed_parts() -> None:
    text = compare(None, "sale.order")
    assert "Fields new: tag_ids many2many (sale.tag)" in text
    assert 'state: selection "Status" [done, draft] -> selection "Status" [draft, sale]' in text
    assert 'note: text "Terms" -> html "Terms"' in text
    assert 'Buttons gone: action_done "Lock"' in text
    assert 'Buttons new: action_lock "Lock"' in text


def test_choices_unknown_in_one_version_are_not_a_change() -> None:
    assert "policy" not in compare(None, "sale.order")


def test_a_module_lists_the_models_that_came_and_went() -> None:
    text = compare("sale")
    assert "no longer touches: sale.old" in text
    assert "touches now: sale.tag" in text
    assert "sale.order:" in text


def test_what_exists_in_one_version_only_is_not_called_removed() -> None:
    assert "exists only in Odoo 20.0" in compare("rental")
    text = compare(None, "sale.tag")
    assert "only in Odoo 20.0" in text
    assert "Look for a new name" in text


def test_a_module_that_did_not_change_says_so() -> None:
    text = compare_text(("16.0", OLD), ("16.0", OLD), ["sale"], [])
    assert "No field, status or button differs" in text


@pytest.mark.parametrize("asked", [(None,), ("nothing",), (None, "no.model")])
def test_nothing_to_compare_is_an_error(asked: tuple[str | None, ...]) -> None:
    with pytest.raises(ToolError):
        compare(*asked)


def test_long_lists_are_cut_with_a_count() -> None:
    many = {f"f{i:03}": {"type": "char"} for i in range(MAX_NAMES + 5)}
    few_graph = {"models": {"a": model("m", {})}, "uses": {}}
    many_graph = {"models": {"a": model("m", many)}, "uses": {}}
    text = compare_text(("16.0", few_graph), ("20.0", many_graph), [], ["a"])
    assert "and 5 more" in text
