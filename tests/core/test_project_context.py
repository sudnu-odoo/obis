"""A project's context: instructions, files and the client's own customizations, read
by every session of the project."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from odoo_ai.core import project_context
from odoo_ai.core.attachments import PdfTools
from odoo_ai.core.providers import Provider
from odoo_ai.core.workspace import Workspace

FIXTURES = Path(__file__).parents[1] / "fixtures"
STUDIO_DATA = """<?xml version="1.0" encoding="utf-8"?>
<odoo>
  <record id="field_credit_hold" model="ir.model.fields">
    <field name="name">x_studio_credit_hold</field>
    <field name="model">res.partner</field>
    <field name="ttype">boolean</field>
  </record>
  <record id="partner_acme" model="res.partner">
    <field name="name">Real Customer Ltd</field>
    <field name="email">boss@real-customer.com</field>
  </record>
</odoo>
"""


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    workspace = Workspace(tmp_path)
    workspace.create_project("Acme")
    return workspace


def studio_zip(folder: Path) -> Path:
    module = folder / "src/studio_customization"
    (module / "data").mkdir(parents=True)
    (module / "__manifest__.py").write_text(
        "{'name': 'Studio customizations', 'data': ['data/ir_model_fields.xml']}"
    )
    (module / "data/ir_model_fields.xml").write_text(STUDIO_DATA)
    (module / "data/res_partner.csv").write_text("id,name\n1,Real Customer Ltd\n")
    if shutil.which("zip") is None:
        return module
    archive = folder / "customizations.zip"
    subprocess.run(
        ["zip", "-qr", str(archive), "studio_customization"], cwd=folder / "src", check=True
    )
    return archive


def custom_repo(folder: Path, names: list[str]) -> Path:
    repo = folder / "repo"
    for name in names:
        (repo / name).mkdir(parents=True)
        (repo / name / "__manifest__.py").write_text("{'name': 'X'}")
    return repo


def test_instructions_are_kept_per_project(ws: Workspace):
    assert project_context.read(ws, "Acme").instructions == ""
    project_context.set_instructions(ws, "Acme", "Client sells furniture; one warehouse.")
    assert project_context.read(ws, "Acme").instructions == "Client sells furniture; one warehouse."


def test_files_are_added_and_removed(ws: Workspace, tmp_path: Path):
    notes = tmp_path / "meeting notes.md"
    notes.write_text("They invoice per delivery.")
    assert project_context.add_file(ws, "Acme", notes).name == "meeting notes.md"
    assert len(project_context.read(ws, "Acme").files) == 1
    project_context.remove_file(ws, "Acme", "meeting notes.md")
    assert project_context.read(ws, "Acme").files == []


def test_any_file_can_be_added_like_in_claude_desktop(ws: Workspace, tmp_path: Path):
    exe = tmp_path / "tool.exe"
    exe.write_bytes(bytes([77, 90, 0, 0, 144]))
    project_context.add_file(ws, "Acme", exe)
    assert project_context.overview(ws, "Acme").files[0].shown == "tool.exe"


def test_a_studio_export_is_imported_as_it_is(ws: Workspace, tmp_path: Path):
    modules = project_context.import_studio(ws, "Acme", studio_zip(tmp_path))
    assert [(m.name, m.source) for m in modules] == [("studio_customization", "studio")]
    folder = project_context.modules_dir(ws, "Acme") / "studio_customization"
    assert (folder / "data/ir_model_fields.xml").read_text() == STUDIO_DATA
    assert (folder / "data/res_partner.csv").exists()


def test_custom_modules_are_found_in_a_folder_and_removed(ws: Workspace, tmp_path: Path):
    for name in ["acme_sale", "acme_stock"]:
        module = tmp_path / "repo" / name
        (module / "models").mkdir(parents=True)
        (module / "__manifest__.py").write_text("{'name': 'X', 'depends': ['sale']}")
        (module / "models/sale.py").write_text("from odoo import models\n")
    (tmp_path / "repo/.git").mkdir()
    modules = project_context.import_modules(ws, "Acme", tmp_path / "repo")
    assert [m.name for m in modules] == ["acme_sale", "acme_stock"]
    assert modules[0].source == "module"
    assert len(project_context.read(ws, "Acme").modules) == 2
    project_context.remove_module(ws, "Acme", "acme_sale")
    assert len(project_context.read(ws, "Acme").modules) == 1


def test_a_folder_without_modules_is_refused(ws: Workspace, tmp_path: Path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match=r"__manifest__\.py"):
        project_context.import_modules(ws, "Acme", tmp_path / "empty")


def test_the_ai_is_told_what_the_project_holds_and_only_then(ws: Workspace, tmp_path: Path):
    first = project_context.prompt(ws, "Acme")
    assert first is not None and "Instructions" not in first, "nothing but the memory"
    assert project_context.prompt(ws, "") is None, "no project"
    project_context.set_instructions(ws, "Acme", "Two companies.")
    project_context.set_description(ws, "Acme", "Furniture retailer moving from SAP.")
    assert project_context.read(ws, "Acme").description == "Furniture retailer moving from SAP."
    project_context.import_studio(ws, "Acme", studio_zip(tmp_path))
    text = project_context.prompt(ws, "Acme")
    assert text is not None
    for said in [
        "Two companies.",
        "Furniture retailer moving from SAP.",
        "studio_customization (Studio)",
        str(project_context.dir(ws, "Acme")),
    ]:
        assert said in text, text


def test_the_overview_lists_every_drawing_and_every_file_of_the_project(
    ws: Workspace, tmp_path: Path
):
    a = ws.create_session("Acme", "Approvals", Provider.CLAUDE)
    ws.create_session("Acme", "Empty one", Provider.CLAUDE)
    ws.write_scene(
        a.id,
        '{"type":"excalidraw","version":2,"elements":[{"id":"1","type":"rectangle",'
        '"isDeleted":false},{"id":"2","type":"text","isDeleted":true}],"appState":{},'
        '"files":{}}',
    )
    attached = ws.session_dir(a.id) / "attachments"
    attached.mkdir()
    (attached / "quotation.md").write_text("# quotation.pdf\n\nA report…")
    (attached / "quotation-layout.png").write_bytes(b"png")
    notes = tmp_path / "kickoff.md"
    notes.write_text("Kickoff")
    project_context.add_file(ws, "Acme", notes)

    o = project_context.overview(ws, "Acme")
    assert len(o.drawings) == 1, "an empty diagram is not a drawing"
    assert (o.drawings[0].title, o.drawings[0].elements) == ("Approvals", 1)
    assert [(f.shown, f.session_title) for f in o.files] == [
        ("kickoff.md", None),
        ("quotation.pdf", "Approvals"),
    ]
    text = project_context.open_file(ws, "Acme", a.id, False, "quotation.md").text
    assert text is not None and "A report" in text
    assert project_context.open_file(ws, "Acme", None, False, "kickoff.md").text == "Kickoff"
    with pytest.raises(ValueError):
        project_context.open_file(ws, "Acme", None, False, "../../etc/passwd")


def test_the_overview_has_the_ui_s_shape(ws: Workspace):
    s = ws.create_session("Acme", "Spec", Provider.CLAUDE)
    ws.write_scene(s.id, '{"type":"excalidraw","elements":[{"id":"1"}]}')
    dumped = project_context.overview(ws, "Acme").model_dump(by_alias=True)
    assert dumped["drawings"][0].keys() == {"sessionId", "title", "updatedAt", "elements"}


def test_a_file_is_kept_as_it_was_uploaded(ws: Workspace):
    xlsx = FIXTURES / "prices.xlsx"
    f = project_context.add_file(ws, "Acme", xlsx)
    assert f.name == "prices.xlsx"
    again = project_context.add_file(ws, "Acme", xlsx)
    assert again.name != "prices.xlsx", "a second upload must not overwrite the first"
    stored = ws.root / "Acme/.context/attachments" / f.name
    assert stored.read_bytes() == xlsx.read_bytes()
    assert len(project_context.read(ws, "Acme").files) == 2


def test_a_new_studio_export_replaces_the_old_one_and_keeps_the_modules(
    ws: Workspace, tmp_path: Path
):
    project_context.import_modules(ws, "Acme", custom_repo(tmp_path, ["acme_sale"]))
    project_context.import_studio(ws, "Acme", studio_zip(tmp_path))
    other = tmp_path / "other/studio_customization_v2"
    other.mkdir(parents=True)
    (other / "__manifest__.py").write_text("{'name': 'Studio'}")
    assert len(project_context.import_studio(ws, "Acme", other)) == 1
    modules = project_context.read(ws, "Acme").modules
    assert [(m.name, m.source) for m in modules] == [
        ("acme_sale", "module"),
        ("studio_customization_v2", "studio"),
    ]


def test_custom_modules_remember_where_they_came_from_even_without_python(
    ws: Workspace, tmp_path: Path
):
    repo = custom_repo(tmp_path, ["acme_report"])
    modules = project_context.import_modules(ws, "Acme", repo)
    assert modules[0].source == "module", "picked as a module"
    assert modules[0].path == str(repo / "acme_report")
    assert project_context.read(ws, "Acme").modules[0].path == str(repo / "acme_report")


def test_each_project_has_its_own_memory_the_ai_may_write(ws: Workspace):
    ws.create_project("Other")
    assert project_context.read(ws, "Acme").memory == ""
    project_context.set_memory(ws, "Acme", "- They call quotations 'offers'.")
    assert project_context.read(ws, "Acme").memory == "- They call quotations 'offers'."
    assert project_context.read(ws, "Other").memory == ""
    text = project_context.prompt(ws, "Acme")
    assert text is not None and "'offers'" in text
    assert str(project_context.memory_file(ws, "Acme")) in text, "where to add to it"


def test_a_folder_of_modules_is_linked_not_copied_and_each_module_can_be_left_out(
    ws: Workspace, tmp_path: Path
):
    repo = custom_repo(tmp_path, ["telbix_barcode", "telbix_mrp"])
    folder = project_context.add_module_folder(ws, "Acme", repo)
    assert folder.path == str(repo)
    assert folder.modules == ["telbix_barcode", "telbix_mrp"]
    (repo / "telbix_sale").mkdir()
    (repo / "telbix_sale/__manifest__.py").write_text("{}")
    assert project_context.read(ws, "Acme").module_folders[0].modules == [
        "telbix_barcode",
        "telbix_mrp",
        "telbix_sale",
    ]
    project_context.leave_out_module(ws, "Acme", folder.path, "telbix_mrp")
    assert project_context.read(ws, "Acme").module_folders[0].modules == [
        "telbix_barcode",
        "telbix_sale",
    ]
    assert (repo / "telbix_mrp").is_dir(), "never deleted from the disk"
    project_context.remove_module_folder(ws, "Acme", folder.path)
    assert project_context.read(ws, "Acme").module_folders == []


def test_a_folder_without_modules_cannot_be_linked(ws: Workspace, tmp_path: Path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError):
        project_context.add_module_folder(ws, "Acme", tmp_path / "empty")


def test_a_project_has_several_databases(ws: Workspace):
    assert project_context.read(ws, "Acme").databases == []
    for database in ["specs_acme", "specs_acme_copy", "specs_acme"]:
        project_context.link_database(ws, "Acme", database)
    assert project_context.read(ws, "Acme").databases == ["specs_acme", "specs_acme_copy"]
    project_context.unlink_database(ws, "Acme", "specs_acme")
    assert project_context.read(ws, "Acme").databases == ["specs_acme_copy"]


def test_the_project_settings_file_has_the_rust_shape(ws: Workspace, tmp_path: Path):
    project_context.link_database(ws, "Acme", "specs_acme")
    project_context.set_included(ws, "Acme", "specs_acme", "studio", False)
    folder = project_context.add_module_folder(ws, "Acme", custom_repo(tmp_path, ["a"]))
    saved = json.loads((project_context.dir(ws, "Acme") / "project.json").read_text())
    assert saved == {
        "databases": ["specs_acme"],
        "without_studio": ["specs_acme"],
        "module_folders": [{"path": folder.path}],
    }
    [linked] = project_context.linked_databases(ws, "Acme")
    assert (linked.is_default, linked.client_modules, linked.studio) == (True, True, False)


def test_a_database_belongs_to_one_project(ws: Workspace):
    ws.create_project("Other")
    project_context.link_database(ws, "Acme", "specs_acme")
    assert project_context.owner_of(ws, "specs_acme") == "Acme"
    with pytest.raises(ValueError, match="belongs to the project Acme"):
        project_context.link_database(ws, "Other", "specs_acme")


def test_a_line_of_memory_can_be_forgotten(ws: Workspace):
    project_context.set_memory(ws, "Acme", "- One warehouse.\n- They say offer.")
    project_context.forget_memory(ws, "Acme", "- One warehouse.")
    assert project_context.read(ws, "Acme").memory == "- They say offer."


def test_a_failed_import_keeps_the_module_and_leaves_no_unpacked_files(
    ws: Workspace, tmp_path: Path
):
    project_context.import_studio(ws, "Acme", studio_zip(tmp_path))
    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        project_context.import_studio(ws, "Acme", broken)
    context = project_context.dir(ws, "Acme")
    kept = context / "modules/studio_customization/data/ir_model_fields.xml"
    assert "x_studio_credit_hold" in kept.read_text()
    leftovers = [
        e.name
        for e in [*context.iterdir(), *(context / "modules").iterdir()]
        if e.name.startswith(".tmp") or "import" in e.name
    ]
    assert leftovers == []


def test_reading_a_projects_context_creates_no_folders(ws: Workspace, tmp_path: Path):
    project_context.read(ws, "Acme")
    project_context.prompt(ws, "Acme")
    project_context.memory_file(ws, "Acme")
    assert not (tmp_path / "Acme/.context").exists()


def test_a_file_opens_from_the_project_and_pictures_have_a_preview(ws: Workspace, tmp_path: Path):
    picture = tmp_path / "floor.png"
    picture.write_bytes(b"\x89PNG fake")
    notes = tmp_path / "notes.md"
    notes.write_text("text")
    project_context.add_file(ws, "Acme", picture)
    project_context.add_file(ws, "Acme", notes)
    tools = PdfTools()

    path = project_context.file_path(ws, "Acme", None, False, "floor.png")
    assert path.read_bytes() == b"\x89PNG fake"
    preview = project_context.file_preview(ws, "Acme", "floor.png", tools)
    assert preview is not None and preview.startswith("data:image/png;base64,")
    assert project_context.file_preview(ws, "Acme", "notes.md", tools) is None
    for outside in ["missing.pdf", "../project.json"]:
        with pytest.raises(ValueError):
            project_context.file_path(ws, "Acme", None, False, outside)
    with pytest.raises(ValueError):
        project_context.file_preview(ws, "Acme", "..", tools)


def test_files_the_ai_makes_in_a_session_are_listed_as_its_outputs(ws: Workspace):
    s = ws.create_session("Acme", "Valuation", Provider.CLAUDE)
    out = ws.session_dir(s.id) / project_context.OUTPUTS
    out.mkdir()
    (out / "check.md").write_text("Totals match")

    made = [f for f in project_context.overview(ws, "Acme").files if f.output]
    assert [f.session_id for f in made] == [s.id]
    text = project_context.open_file(ws, "Acme", s.id, True, "check.md").text
    assert text == "Totals match"
    with pytest.raises(ValueError):
        project_context.open_file(ws, "Acme", s.id, False, "check.md")


def test_a_spreadsheet_the_ai_made_reads_as_a_table(ws: Workspace):
    s = ws.create_session("Acme", "Prices", Provider.CLAUDE)
    out = ws.session_dir(s.id) / project_context.OUTPUTS
    out.mkdir()
    shutil.copy(FIXTURES / "prices.xlsx", out / "prices.xlsx")
    text = project_context.open_file(ws, "Acme", s.id, True, "prices.xlsx").text
    assert text is not None
    lines = [line for line in text.splitlines() if line.startswith("|")]
    assert len(lines) >= 3, text
    assert "---" in lines[1], text
    assert "| Chair | 120 | buyer@client.com |" in lines
