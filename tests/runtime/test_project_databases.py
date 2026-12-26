import shutil

import pytest

from obis.core import project_context
from obis.core import project_databases as pdb
from obis.core.providers import Provider
from obis.core.transcript import User
from obis.core.workspace import Workspace
from obis.mcp.odoo_session import project_database
from obis.runtime.databases import NewDatabase
from obis.runtime.runtime import ADDONS_MOUNT
from obis.runtime.sources import Edition


@pytest.fixture
def project(env):
    ws = Workspace(env.dir / "specs")
    ws.create_project("Acme")
    return ProjectEnv(env, ws)


class ProjectEnv:
    def __init__(self, env, ws):
        self.env, self.ws, self.runtime = env, ws, env.runtime
        self.repo = env.dir / "client-repo"

    def client_module(self, name, manifest="{'name': 'Client module'}"):
        folder = self.repo / name
        folder.mkdir(parents=True)
        (folder / "__manifest__.py").write_text(manifest)
        (folder / "models.py").write_text("x = 1\n\ny = 2\n")
        project_context.add_module_folder(self.ws, "Acme", self.repo)

    def chat(self, project="Acme"):
        return self.ws.create_session(project, "Discount approval", Provider.CLAUDE).id

    def prepare(self, chat, lines=None):
        progress = (lambda p: lines.append(str(p))) if lines is not None else (lambda p: None)
        try:
            return pdb.database_for_odoo(self.ws, chat, self.runtime, progress)
        except pdb.NoDatabaseYet:
            return pdb.create_session_database(
                self.ws, chat, self.runtime, "19.0", False, progress=progress
            )

    def state_of(self, db, module):
        found = pdb.details(self.ws, "Acme", db, self.runtime)
        return next(s.state for s in found.module_states if s.name == module)

    def installed_on(self, db, module):
        return module in self.env.engine.dbs[db].modules

    def calls(self, flag):
        return [
            j
            for j in self.env.engine.jobs
            if "--stop-after-init" in j.command and flag in j.command
        ]


def new_project_database(label, client_modules, studio):
    return pdb.NewProjectDatabase(
        label=label,
        version="19.0",
        enterprise=False,
        demo_data=False,
        apps=[],
        client_modules=client_modules,
        studio=studio,
    )


def test_a_chat_in_a_project_without_a_database_gets_one_with_the_client_modules(project):
    project.client_module("acme_sale")
    chat = project.chat()
    db = project.prepare(chat)
    assert [d.name for d in project_context.linked_databases(project.ws, "Acme")] == [db]
    assert project.ws.session(chat).database == db
    assert project.installed_on(db, "acme_sale")
    job = project.calls("-i")[-1]
    assert job.mounts[project.repo.resolve()] == f"{ADDONS_MOUNT}/0"


def test_a_chat_on_a_database_outside_the_project_moves_to_the_projects_database(project):
    project.client_module("acme_sale")
    project_db = project.prepare(project.chat())
    outside = project.runtime.create_database(
        NewDatabase(label="Elsewhere", version="19.0", modules=[], demo_data=False)
    ).name
    chat = project.chat()
    project.ws.set_database(chat, outside)
    assert project.prepare(chat) == project_db
    assert project.ws.session(chat).database == project_db


def test_client_modules_added_after_the_database_are_installed_when_added(project):
    db = project.prepare(project.chat())
    project.client_module("acme_stock")
    pdb.install_on_all(project.ws, "Acme", project.runtime)
    assert project.installed_on(db, "acme_stock")


def test_new_chats_use_the_default_database(project):
    first = pdb.create(project.ws, "Acme", new_project_database("One", True, True), project.runtime)
    second = pdb.create(
        project.ws, "Acme", new_project_database("Two", True, True), project.runtime
    )
    pdb.set_default(project.ws, "Acme", second)
    assert project.prepare(project.chat()) == second != first


def test_a_session_is_about_the_version_of_the_database_it_uses(project):
    old = new_project_database("Old", False, False).model_copy(update={"version": "18.0"})
    first = pdb.create(project.ws, "Acme", old, project.runtime)
    second = pdb.create(
        project.ws, "Acme", new_project_database("New", False, False), project.runtime
    )
    chat = project.chat()
    project.prepare(chat)
    assert project.ws.session(chat).version == "18.0", "the default database, picked by itself"
    pdb.use_database(project.ws, chat, second, project.runtime)
    assert project.ws.session(chat).version == "19.0"
    pdb.use_database(project.ws, chat, None, project.runtime)
    assert project.ws.session(chat).database is None
    prompt = project_context.prompt(project.ws, "Acme")
    assert first != second and "Odoo versions of the project's databases: 18.0, 19.0." in prompt


def test_a_standard_database_never_gets_the_client_modules_until_asked(project):
    project.client_module("acme_sale")
    db = pdb.create(project.ws, "Acme", new_project_database("Std", False, False), project.runtime)
    assert not project.installed_on(db, "acme_sale")
    pdb.install_on(project.ws, "Acme", [db], pdb.CLIENT_MODULES, project.runtime)
    assert project.installed_on(db, "acme_sale")


def test_installed_client_modules_are_up_to_date_until_their_files_change(project):
    project.client_module("acme_sale")
    project.client_module("acme_stock")
    db = project.prepare(project.chat())
    assert project.state_of(db, "acme_sale") == pdb.UpToDate()
    (project.repo / "acme_stock" / "models.py").write_text("# changed by the consultant")
    assert project.state_of(db, "acme_stock") == pdb.UpdateReady()
    assert project.state_of(db, "acme_sale") == pdb.UpToDate()


def test_changed_client_modules_wait_for_update_now(project):
    project.client_module("acme_stock")
    db = project.prepare(project.chat())
    (project.repo / "acme_stock" / "models.py").write_text("# changed")
    project.client_module("acme_report")
    pdb.install_on_all(project.ws, "Acme", project.runtime)
    project.prepare(project.chat())
    assert project.calls("-u") == []
    pdb.install_on(project.ws, "Acme", [db], pdb.CLIENT_MODULES, project.runtime)
    update = project.calls("-u")[-1].command
    assert update[update.index("-u") + 1] == "acme_stock"
    assert project.state_of(db, "acme_stock") == pdb.UpToDate()


def test_adding_client_modules_to_a_project_without_a_database_makes_none(project):
    project.client_module("acme_sale")
    pdb.install_on_all(project.ws, "Acme", project.runtime)
    assert project.runtime.databases() == []


def test_a_loose_chat_without_customizations_gets_no_database_from_here(project):
    chat = project.chat(project="")
    assert pdb.database_for_odoo(project.ws, chat, project.runtime) is None


def test_the_chat_shows_what_odoo_waits_for(project):
    project.client_module("acme_sale")
    project.client_module("acme_stock")
    lines = []
    project.prepare(project.chat(), lines)
    assert lines == [
        "Creating database 19.0 named Acme custom setup…",
        "Installing custom modules… 1 of 2",
        "Installing custom modules… 2 of 2",
    ]


def test_a_module_with_a_missing_dependency_is_not_installed_and_the_others_are(project):
    project.client_module("acme_invoice", "{'name': 'X', 'depends': ['base', 'partner_firstname']}")
    project.client_module("acme_sale", "{'name': 'Y', 'depends': ['sale']}")
    db = project.prepare(project.chat())
    assert project.state_of(db, "acme_invoice") == pdb.CantInstall(
        reason=pdb.MissingDependency(module="partner_firstname")
    )
    assert project.state_of(db, "acme_sale") == pdb.UpToDate()
    assert not project.installed_on(db, "acme_invoice")


def test_a_module_for_another_odoo_version_is_not_installed(project):
    project.client_module("acme_old", "{'name': 'X', 'version': '16.0.1.0.0'}")
    db = project.prepare(project.chat())
    assert project.state_of(db, "acme_old") == pdb.CantInstall(
        reason=pdb.OtherVersion(version="16.0")
    )


def test_a_module_odoo_refuses_says_what_odoo_said(project):
    project.client_module("acme_bad")
    project.client_module("acme_sale")
    project.env.engine.failing_modules = {"acme_bad"}
    with pytest.raises(Exception, match="acme_bad"):
        project.prepare(project.chat())
    db = project.runtime.databases()[0]
    state = project.state_of(db, "acme_bad")
    assert state.kind == "cantInstall" and state.reason.kind == "odooError"
    assert project.installed_on(db, "acme_sale")


def test_a_module_gone_from_the_folder_but_still_installed_is_shown_as_removed(project):
    project.client_module("acme_legacy")
    project.client_module("acme_sale")
    db = project.prepare(project.chat())
    shutil.rmtree(project.repo / "acme_legacy")
    assert project.state_of(db, "acme_legacy") == pdb.RemovedFromFolder()


def test_a_database_belongs_to_one_project_only(project):
    db = project.prepare(project.chat())
    project.ws.create_project("Other")
    assert pdb.owners(project.ws) == {db: "Acme"}
    with pytest.raises(Exception, match="belongs to the project Acme"):
        pdb.own_customizations(project.ws, db)


def test_a_database_outside_projects_gets_client_modules_too(project):
    db = project.runtime.create_database(
        NewDatabase(label="Sales demo", version="19.0", modules=[], demo_data=False)
    ).name
    owner = pdb.own_customizations(project.ws, db)
    assert owner == f".databases/{db}"
    chat = project.chat(project="")
    project.ws.set_database(chat, db)
    folder = project.env.dir / "loose"
    (folder / "loose_mod").mkdir(parents=True)
    (folder / "loose_mod" / "__manifest__.py").write_text("{}")
    project_context.add_module_folder(project.ws, owner, folder)
    assert pdb.database_for_odoo(project.ws, chat, project.runtime) == db
    assert project.installed_on(db, "loose_mod")


def test_the_version_of_a_new_database_comes_from_the_client_modules(project):
    assert pdb.client_modules_version(project.ws, "Acme").model_dump() == {"kind": "unknown"}
    project.client_module("acme_a", "{'version': '17.0.1.0.0'}")
    assert pdb.client_modules_version(project.ws, "Acme").model_dump() == {
        "kind": "one",
        "versions": "17.0",
    }
    project.client_module("acme_b", "{'version': 'saas~17.4.1.0.0'}")
    assert pdb.client_modules_version(project.ws, "Acme").model_dump() == {
        "kind": "mixed",
        "versions": ["17.0", "17.4"],
    }


def test_deleting_a_project_database_drops_it_and_the_project_forgets_it(project):
    db = project.prepare(project.chat())
    with pytest.raises(Exception, match="not one of the project"):
        pdb.delete(project.ws, "Acme", "specs_other", project.runtime)
    pdb.delete(project.ws, "Acme", db, project.runtime)
    assert project.runtime.databases() == []
    assert project_context.linked_databases(project.ws, "Acme") == []


def test_deleting_a_project_deletes_its_databases(project):
    project.prepare(project.chat())
    pdb.delete_project(project.ws, "Acme", project.runtime)
    assert project.runtime.databases() == []


def test_the_details_show_the_size_and_the_lines_of_custom_code(project):
    project.client_module("acme_sale")
    chat = project.chat()
    db = project.prepare(chat)
    found = pdb.details(project.ws, "Acme", db, project.runtime)
    shown = found.model_dump(by_alias=True)
    assert set(shown) == {
        "name",
        "label",
        "version",
        "enterprise",
        "isDefault",
        "clientModules",
        "studio",
        "running",
        "lastUsed",
        "chats",
        "moduleStates",
        "studioState",
        "sizeBytes",
        "customLines",
    }
    assert found.size_bytes > 0 and found.custom_lines == 3 and found.chats == 1
    assert shown["moduleStates"] == [{"name": "acme_sale", "state": {"kind": "upToDate"}}]


def test_a_projects_first_database_is_enterprise_when_this_computer_has_it(project):
    community = project.prepare(project.chat())
    assert not project.runtime.database_info(community).enterprise

    project.runtime.ensure_source("19.0")
    project.runtime.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    made = pdb.create_session_database(project.ws, project.chat(), project.runtime, "19.0", False)
    assert project.runtime.database_info(made).enterprise


def test_naming_the_version_in_the_chat_is_enough_to_get_a_database(project):
    project.runtime.ensure_source("19.0")
    chat = project.chat()
    folder = project.ws.session_dir(chat)

    def database():
        return project_database(folder, project.runtime, demo_data=False)

    assert database() is None, "nobody said which version"

    project.ws.append_transcript(chat, [User(text="/version-sh-19.0 Write the spec")])
    made = database()
    assert project.runtime.database_info(made).version == "19.0"
    assert database() == made


def test_the_database_named_in_the_chat_is_made_with_the_apps_asked_for(project):
    project.runtime.ensure_source("19.0")
    chat = project.chat()
    project.ws.append_transcript(chat, [User(text="/version-sh-19.0 Write the spec")])
    folder = project.ws.session_dir(chat)
    made = project_database(folder, project.runtime, demo_data=False, apps=["sale"])
    assert project.runtime.database_info(made).modules == ["sale"]


def test_the_database_in_use_is_told_without_making_one(project):
    chat = project.chat()
    assert pdb.database_in_use(project.ws, chat, project.runtime) is None
    assert project.runtime.databases() == []
    made = project.prepare(chat)
    assert pdb.database_in_use(project.ws, chat, project.runtime) == made
