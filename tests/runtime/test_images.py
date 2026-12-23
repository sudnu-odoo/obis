from odoo_ai.runtime.images import REVISION, runtime_image, series, ubuntu_release


def test_each_version_runs_on_the_series_whose_libraries_it_needs():
    assert [series(v) for v in ("16.0", "20.0", "saas-17.1", "saas-18.4", "saas-19.4")] == [
        "16.0",
        "20.0",
        "18.0",
        "18.0",
        "20.0",
    ]


def test_the_image_name_changes_with_the_recipe_revision():
    assert runtime_image("saas-19.2") == f"odoo-ai-runtime:20.0-r{REVISION}"


def test_each_series_is_built_on_the_ubuntu_odoo_uses():
    assert [ubuntu_release(v) for v in ("16.0", "17.0", "18.0", "saas-17.1")] == [
        "jammy",
        "jammy",
        "noble",
        "noble",
    ]
