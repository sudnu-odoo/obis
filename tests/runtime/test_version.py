import pytest

from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.version import OdooVersion, latest_saas


def v(text: str) -> OdooVersion:
    return OdooVersion.parse(text)


def test_the_latest_saas_is_the_newest_online_version():
    assert latest_saas(["19.0", "saas-18.4", "master", "saas-19.2", "saas-19.1"]) == "saas-19.2"
    assert latest_saas(["19.0"]) is None


def test_parses_branch_names_and_nothing_else():
    for ok in ["17.0", "19.0", "saas-18.2"]:
        assert str(v(ok)) == ok
    for bad in [
        "",
        "19",
        "19.",
        "v19.0",
        "saas-19",
        "--upload-pack=x",
        "19.0;x",
        "../19.0",
        "19.0.1",
    ]:
        with pytest.raises(OdooError):
            v(bad)


def test_orders_by_release():
    names = sorted(v(x) for x in ["19.0", "saas-18.2", "17.0", "18.0", "saas-17.2"])
    assert [str(n) for n in names] == ["17.0", "saas-17.2", "18.0", "saas-18.2", "19.0"]


def test_tells_saas_and_release_branches_apart():
    assert v("saas-18.2").saas and not v("18.0").saas
    assert v("saas-18.2").major == 18
    assert v("18.0").is_release_branch() and v("saas-18.2").is_release_branch()
    assert not v("18.1").is_release_branch() and not v("saas-18.0").is_release_branch()


def test_lists_were_trees_up_to_17():
    for version, kind in [
        ("16.0", "tree"),
        ("17.0", "tree"),
        ("saas-17.2", "list"),
        ("19.0", "list"),
    ]:
        assert v(version).list_view_type() == kind


def test_a_database_says_its_own_version():
    assert str(OdooVersion.from_module_version("19.0.1.3")) == "19.0"
    assert str(OdooVersion.from_module_version("saas~19.2.1.3")) == "saas-19.2"
    assert OdooVersion.from_module_version("nonsense") is None
