import threading

import httpx
import pytest
from runtime_fakes import FakeDatabase

from obis.runtime.databases import NewDatabase, session_database, set_session_database
from obis.runtime.docker_engine import EngineState
from obis.runtime.errors import OdooError
from obis.runtime.runtime import COMMUNITY_MOUNT, DATA_MOUNT, ENTERPRISE_MOUNT
from obis.runtime.sources import Edition


def new_db(label: str, modules: list[str], version: str = "19.0", **more) -> NewDatabase:
    return NewDatabase(label=label, version=version, modules=modules, demo_data=True, **more)


def installs(env) -> list[list[str]]:
    return [job.command for job in env.engine.jobs if "--stop-after-init" in job.command]


def test_first_use_of_a_version_gets_the_source_and_the_engine_once(env):
    rt = env.runtime
    rt.ensure_database("20.0", ["sale"], True)
    rt.ensure_database("20.0", ["stock"], True)
    assert rt.ready_versions() == ["20.0"]
    assert env.engine.built == [("obis-runtime:20.0-r2", {"VERSION": "20.0", "UBUNTU": "noble"})]


def test_creates_the_database_with_odoo_bin_in_a_container(env):
    name = env.runtime.ensure_database("19.0", ["sale", "stock"], True)
    assert name == "specs_19_0_sale_stock_demo"
    job = env.engine.jobs[-1]
    assert job.image == "obis-runtime:19.0-r2"
    assert job.command[:3] == [f"{COMMUNITY_MOUNT}/odoo-bin", "-d", name]
    assert "-i" in job.command and "sale,stock" in job.command
    assert job.command[-2:] == ["--with-demo", "--stop-after-init"]
    assert job.mounts == {(env.runtime.source_dir("19.0")).resolve(): COMMUNITY_MOUNT}
    assert job.writable == {env.runtime.data_dir(): DATA_MOUNT}
    assert name in env.runtime.databases()


def test_an_existing_database_is_reused_without_setup(env):
    env.runtime.ensure_database("19.0", [], False)
    count = len(env.engine.jobs)
    env.runtime.ensure_database("19.0", [], False)
    assert len(env.engine.jobs) == count


def test_a_failed_creation_is_cleaned_up(env):
    env.engine.failing_modules = {"broken"}
    with pytest.raises(OdooError, match=r"Could not create the Odoo 19\.0 database with broken"):
        env.runtime.ensure_database("19.0", ["broken"], True)
    assert env.runtime.databases() == []


def test_delete_removes_the_database_and_its_files(env):
    rt = env.runtime
    name = rt.ensure_database("19.0", [], True)
    files = rt.filestore(name)
    files.mkdir(parents=True)
    rt.delete_database(name)
    assert name not in rt.databases()
    assert not files.exists()
    assert name not in rt.load_catalog()
    with pytest.raises(OdooError, match="Only databases made by this app"):
        rt.drop_database("customer")


def test_runs_reuses_and_stops_a_server(env):
    rt = env.runtime
    name = rt.ensure_database("19.0", [], True)
    running = rt.ensure_running("19.0", name)
    assert httpx.get(running.url() + "/web/health").status_code == 200
    assert rt.ensure_running("19.0", name) == running
    assert env.engine.jobs[-1].command[-1] == "--log-level=warn"
    assert rt.is_running(name)
    rt.stop_all()
    assert not rt.is_running(name)


def test_a_server_that_dies_while_starting_leaves_nothing_behind(env):
    rt = env.runtime
    name = rt.ensure_database("19.0", [], True)
    env.engine.dies_on_start = True
    with pytest.raises(OdooError, match=f"Odoo stopped while starting:\nlog of {name}"):
        rt.ensure_running("19.0", name)
    assert env.engine.odoo_container(name) is None


def test_two_callers_starting_the_same_server_share_one(env):
    rt = env.runtime
    name = rt.ensure_database("19.0", [], True)
    found = []
    threads = [
        threading.Thread(target=lambda: found.append(rt.ensure_running("19.0", name)))
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({r.port for r in found}) == 1
    assert sum(1 for j in env.engine.jobs if "--stop-after-init" not in j.command) == 1


def test_two_callers_creating_the_same_database_wait_for_one_creation(env):
    rt = env.runtime
    names = []
    threads = [
        threading.Thread(target=lambda: names.append(rt.ensure_database("19.0", ["sale"], True)))
        for _ in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(names)) == 1
    assert [command[command.index("-i") + 1] for command in installs(env)] == ["base", "sale"]


def test_an_enterprise_folder_is_added_to_the_addons_path(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    rt.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    name = rt.ensure_database("19.0", [], True)
    assert name.endswith("_ee_demo")
    command = env.engine.jobs[-1].command
    path = command[command.index("--addons-path") + 1]
    assert path == f"{ENTERPRISE_MOUNT},{COMMUNITY_MOUNT}/addons"


def test_the_edition_is_chosen_per_database_and_kept_when_it_runs(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    rt.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    community = rt.create_database(new_db("Plain", []))
    assert not community.enterprise
    rt.ensure_running("19.0", community.name)
    assert ENTERPRISE_MOUNT not in env.engine.jobs[-1].mounts.values()
    enterprise = rt.create_database(new_db("Full", [], enterprise=True))
    rt.ensure_running("19.0", enterprise.name)
    assert ENTERPRISE_MOUNT in env.engine.jobs[-1].mounts.values()
    with pytest.raises(OdooError, match=r"Enterprise is not available for Odoo 17\.0"):
        rt.create_database(new_db("x", [], version="17.0", enterprise=True))


def test_a_named_database_is_created_and_listed_with_its_details(env):
    rt = env.runtime
    info = rt.create_database(new_db(" Sales demo ", ["sale"]))
    assert (info.name, info.label, info.auto) == ("specs_db_19_1", "Sales demo", False)
    listed = rt.list_databases()
    assert [d.name for d in listed] == ["specs_db_19_1"]
    assert listed[0].size_bytes > 0 and not listed[0].running
    with pytest.raises(OdooError, match="Give the database a name"):
        rt.create_database(new_db("  ", []))


def test_the_json_shape_matches_the_ui(env):
    info = env.runtime.create_database(new_db("Sales", ["sale"]))
    assert set(info.model_dump(by_alias=True)) == {
        "name",
        "label",
        "version",
        "modules",
        "demoData",
        "enterprise",
        "auto",
        "extraAddons",
        "protected",
        "createdAt",
        "lastUsed",
        "sizeBytes",
        "running",
    }


def test_new_databases_are_numbered_per_version(env):
    rt = env.runtime
    assert rt.suggested_label("19.0") == "db-19-1"
    rt.create_database(new_db("a", []))
    rt.create_database(new_db("b", []))
    assert rt.create_database(new_db("c", [], version="17.0")).name == "specs_db_17_1"
    assert rt.suggested_label("19.0") == "db-19-3"
    assert rt.suggested_label("saas-18.2") == "db-saas-18.2-1"


def test_databases_made_for_screenshots_are_listed_as_automatic_after_the_own(env):
    rt = env.runtime
    auto = rt.ensure_database("19.0", ["sale"], True)
    own = rt.create_database(new_db("Mine", []))
    listed = rt.list_databases()
    assert [d.name for d in listed] == [own.name, auto]
    assert listed[1].label == "Auto 19.0: sale" and listed[1].auto


def test_listing_never_changes_the_catalog_and_adopting_records_old_ones(env):
    rt = env.runtime
    env.engine.dbs["specs_19_0_crm_nodemo"] = FakeDatabase({"base", "crm"}, "19.0")
    env.engine.dbs["specs_empty"] = FakeDatabase(odoo=False)
    assert rt.list_databases()[0].label == "Auto 19.0"
    assert rt.load_catalog() == {}
    rt.adopt_unknown_databases()
    catalog = rt.load_catalog()
    assert catalog["specs_19_0_crm_nodemo"].label == "Auto 19.0: crm"
    assert catalog["specs_19_0_crm_nodemo"].modules == ["crm"]
    assert "specs_empty" not in catalog


def test_rename_changes_only_the_label(env):
    rt = env.runtime
    info = rt.create_database(new_db("Old", ["sale"]))
    rt.rename_database(info.name, "New")
    renamed = rt.database_info(info.name)
    assert renamed.label == "New" and renamed.modules == info.modules
    with pytest.raises(OdooError, match="does not exist any more"):
        rt.rename_database("specs_gone", "x")


def test_duplicate_copies_the_database_its_files_and_details(env):
    rt = env.runtime
    info = rt.create_database(new_db("Original", ["sale"]))
    (rt.filestore(info.name) / "ab").mkdir(parents=True)
    (rt.filestore(info.name) / "ab" / "file").write_text("x")
    rt.ensure_running("19.0", info.name)
    copy = rt.duplicate_database(info.name, "Copy")
    assert copy.name == "specs_db_19_2" and copy.label == "Copy" and copy.modules == ["sale"]
    assert (rt.filestore(copy.name) / "ab" / "file").read_text() == "x"
    assert not rt.is_running(info.name)
    assert copy.name in rt.databases()


def test_a_failed_copy_of_the_files_leaves_no_half_made_duplicate(env):
    rt = env.runtime
    info = rt.create_database(new_db("Original", []))
    rt.filestore(info.name).mkdir(parents=True)
    rt.filestore("specs_db_19_2").mkdir(parents=True)
    with pytest.raises(OSError):
        rt.duplicate_database(info.name, "Copy")
    assert "specs_db_19_2" not in rt.databases()


def test_reset_rebuilds_a_fresh_database_with_the_same_apps(env):
    rt = env.runtime
    info = rt.create_database(new_db("Demo", ["sale"]))
    env.engine.dbs[info.name].modules.add("extra")
    rt.reset_database(info.name)
    assert "extra" not in env.engine.dbs[info.name].modules
    assert rt.database_info(info.name).label == "Demo"


def test_only_missing_apps_are_installed_into_a_database(env):
    rt = env.runtime
    info = rt.create_database(new_db("Demo", ["sale"]))
    rt.install_missing(info.name, ["sale", " stock ", "stock"])
    command = installs(env)[-1]
    assert command[command.index("-i") + 1] == "stock"
    assert rt.database_info(info.name).modules == ["sale", "stock"]
    count = len(env.engine.jobs)
    rt.install_missing(info.name, ["stock"])
    assert len(env.engine.jobs) == count


def test_changed_modules_are_updated(env):
    rt = env.runtime
    info = rt.create_database(new_db("Demo", ["sale"]))
    rt.update_modules(info.name, ["sale"])
    command = installs(env)[-1]
    assert command[command.index("-u") + 1] == "sale"


def test_a_database_runs_with_its_own_extra_addons_folders(env, tmp_path):
    rt = env.runtime
    info = rt.create_database(new_db("Client", []))
    client = tmp_path / "client"
    client.mkdir()
    rt.ensure_running("19.0", info.name)
    rt.set_extra_addons(info.name, [client])
    assert not rt.is_running(info.name)
    rt.ensure_running("19.0", info.name)
    job = env.engine.jobs[-1]
    assert job.mounts[client] == "/odoo/addons/0"
    path = job.command[job.command.index("--addons-path") + 1]
    assert path == f"/odoo/addons/0,{COMMUNITY_MOUNT}/addons"


def test_opening_a_database_starts_it_and_gives_its_login_page(env):
    rt = env.runtime
    info = rt.create_database(new_db("Demo", []))
    url = rt.open_database(info.name)
    assert url.startswith("http://127.0.0.1:") and url.endswith("/web/login")
    assert rt.database_info(info.name).last_used >= info.last_used
    rt.stop_database(info.name)
    assert not rt.is_running(info.name)


def test_a_database_of_the_version_is_reused_with_the_missing_apps_installed(env):
    rt = env.runtime
    info = rt.create_database(new_db("Mine", ["sale"]))
    assert rt.database_for_version("19.0", ["stock"], True) == info.name
    assert "stock" in env.engine.dbs[info.name].modules


def test_without_a_database_of_the_version_a_numbered_one_is_made(env):
    rt = env.runtime
    name = rt.database_for_version("19.0", ["crm"], False)
    info = rt.database_info(name)
    assert (name, info.label, info.demo_data) == ("specs_db_19_1", "db-19-1", False)


def test_an_empty_database_without_odoo_is_never_picked(env):
    rt = env.runtime
    info = rt.create_database(new_db("Mine", []))
    env.engine.dbs[info.name].odoo = False
    assert rt.database_for_version("19.0", [], True) != info.name


def test_a_session_remembers_its_database(tmp_path):
    assert session_database(tmp_path) is None
    set_session_database(tmp_path, "specs_db_19_1")
    assert session_database(tmp_path) == "specs_db_19_1"
    set_session_database(tmp_path, None)
    assert session_database(tmp_path) is None


def test_the_modules_odoo_ships_are_listed_per_version_and_edition(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    assert rt.standard_modules("19.0", True) == ["base", "sale", "stock", "web"]
    rt.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    assert "web_enterprise" in rt.standard_modules("19.0", True)
    assert "web_enterprise" not in rt.standard_modules("19.0", False)


def test_without_the_engine_the_person_is_told_plainly(env):
    env.engine.state_now = EngineState.STOPPED
    with pytest.raises(OdooError, match="The Odoo engine isn't running"):
        env.runtime.list_databases()
    assert not env.runtime.python_ready("19.0")
    env.runtime.stop_all()


def test_a_protected_database_is_kept_as_it_is_and_its_copy_is_not(env):
    rt = env.runtime
    name = rt.create_database(new_db("Client copy", ["sale"])).name
    rt.protect_database(name, True)
    assert rt.is_protected(name) and rt.database_info(name).protected
    jobs = len(env.engine.jobs)
    for change in (
        lambda: rt.install_missing(name, ["stock"]),
        lambda: rt.update_modules(name, ["sale"]),
        lambda: rt.reset_database(name),
    ):
        with pytest.raises(OdooError, match="kept as it is"):
            change()
    assert len(env.engine.jobs) == jobs
    assert not rt.duplicate_database(name, "Try-out").protected
    rt.protect_database(name, False)
    rt.install_missing(name, ["stock"])
    assert "stock" in env.engine.dbs[name].modules
