"""The files made from a version's source: beside it, once, and again when it changes."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from obis.mcp import read_ahead
from obis.mcp.errors import ToolError
from obis.mcp.knowledge import Index


@pytest.fixture
def runtime(tmp_path: Path) -> SimpleNamespace:
    checkout = tmp_path / "checkout"
    module = checkout / "addons" / "shop"
    module.mkdir(parents=True)
    (module / "__manifest__.py").write_text("{}")
    (module / "order.py").write_text(
        "class Order:\n    _name = 'shop.order'\n    def go(self): pass\n"
    )
    linked = tmp_path / "sources" / "20.0"
    linked.mkdir(parents=True)
    (linked / "odoo").symlink_to(checkout)
    return SimpleNamespace(
        checkout=checkout,
        source_dir=lambda version: tmp_path / "sources" / version / "odoo",
        source_dirs_for=lambda version: [checkout] if version == "20.0" else [],
        ready_versions=lambda: ["20.0"],
    )


def test_reading_ahead_writes_beside_the_source_never_in_it(runtime: SimpleNamespace) -> None:
    before = sorted(runtime.checkout.rglob("*"))
    read_ahead.read_ahead(runtime, "20.0")  # type: ignore[arg-type]
    assert sorted(runtime.checkout.rglob("*")) == before
    file = read_ahead.knowledge_file(runtime, "20.0")  # type: ignore[arg-type]
    assert file.parent == runtime.source_dir("20.0").parent
    assert Index.open(file).named("shop.order.go")
    made = file.stat().st_mtime_ns
    assert read_ahead.knowledge_file(runtime, "20.0").stat().st_mtime_ns == made  # type: ignore[arg-type]


def test_a_version_not_here_says_which_are(runtime: SimpleNamespace) -> None:
    with pytest.raises(ToolError, match=r"Odoo 17.0 is not on this computer. Versions here: 20.0"):
        read_ahead.knowledge_file(runtime, "17.0")  # type: ignore[arg-type]
