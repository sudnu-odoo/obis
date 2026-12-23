import asyncio
import importlib
from types import SimpleNamespace

import pytest

from odoo_ai.app.registry import CommandError, command_names, dispatch
from odoo_ai.core.providers import Provider, ProviderStatus
from odoo_ai.core.running import RunningSessions
from odoo_ai.core.workspace import Workspace
from odoo_ai.runtime.setup import Machine, Setup
from odoo_ai.runtime.system import SystemProbe

for module in ("setup", "databases", "project_databases"):
    importlib.import_module(f"odoo_ai.app.commands.{module}")

RUST_COMMANDS = [
    "setup_status",
    "use_found_sources",
    "use_source_folder",
    "github_status_cmd",
    "install_tools",
    "repair_postgres",
    "forget_source",
    "prepare_odoo",
    "setup_report",
    "download_odoo",
    "github_connect",
    "odoo_versions",
    "odoo_published_versions",
    "remove_odoo_version",
    "update_odoo_version",
    "use_odoo_folder",
    "list_databases",
    "create_database",
    "database_form",
    "rename_database",
    "duplicate_database",
    "reset_database",
    "delete_database",
    "start_database",
    "stop_database",
    "project_databases",
    "delete_project_database",
    "create_project_database",
    "set_default_project_database",
    "install_project_customization",
    "database_projects",
    "own_database_customizations",
    "install_project_modules",
    "client_modules_version",
    "set_session_database",
    "odoo_progress",
    "session_waits_for_database",
    "create_session_database",
    "check_environment",
]


class Assistants:
    def __init__(self) -> None:
        self.running = RunningSessions()

    def statuses(self):
        return [
            ProviderStatus(
                provider=Provider.CLAUDE, name="Claude Code", installed=True, logged_in=True
            )
        ]


@pytest.fixture
def ctx(env):
    opened = []
    workspace = Workspace(env.dir / "specs")
    workspace.create_project("Acme")
    setup = Setup(
        env.runtime,
        lambda *_: None,
        Machine(system=SystemProbe, home=env.dir),
        spawn=lambda work: work(),
    )
    return SimpleNamespace(
        runtime=env.runtime,
        setup=setup,
        workspace=workspace,
        assistants=Assistants(),
        settings=SimpleNamespace(load=lambda: SimpleNamespace(demo_data=False)),
        desktop=SimpleNamespace(open_url=opened.append),
        opened=opened,
    )


def call(ctx, command, **args):
    return asyncio.run(dispatch(command, args, ctx))


def test_every_rust_command_of_this_area_is_registered():
    assert set(RUST_COMMANDS) <= set(command_names())


def test_databases_round_trip_in_the_uis_shapes(ctx):
    form = call(ctx, "database_form", version="19.0")
    assert form == {"suggestedLabel": "db-19-1", "enterpriseAvailable": False}
    made = call(
        ctx,
        "create_database",
        database={
            "label": "Sales",
            "version": "19.0",
            "modules": ["sale"],
            "demoData": True,
        },
    )
    assert made["name"] == "specs_db_19_1" and made["demoData"]
    assert call(ctx, "start_database", name=made["name"]).endswith("/web/login")
    assert call(ctx, "list_databases")[0]["running"]
    call(ctx, "stop_database", name=made["name"])
    call(ctx, "delete_database", name=made["name"])
    assert call(ctx, "list_databases") == []


def test_runtime_failures_reach_the_person_as_plain_errors(ctx):
    with pytest.raises(CommandError, match="Give the database a name"):
        call(
            ctx,
            "create_database",
            database={
                "label": " ",
                "version": "19.0",
                "modules": [],
                "demoData": False,
            },
        )


def test_setup_status_and_environment(ctx):
    status = call(ctx, "setup_status")
    assert status["aiReady"] and status["versions"] == []
    report = call(ctx, "check_environment")
    assert {c["key"] for c in report["checks"]} >= {"engine", "ai", "odoo_source"}


def test_a_session_database_is_made_when_the_person_picks_a_version(ctx):
    chat = ctx.workspace.create_session("Acme", "Chat", Provider.CLAUDE).id
    folder = ctx.workspace.session_dir(chat)
    (folder / "odoo-needs-database.txt").write_text("19.0")
    assert call(ctx, "session_waits_for_database", sessionId=chat) == "19.0"
    name = call(ctx, "create_session_database", sessionId=chat, version="19.0")
    assert call(ctx, "project_databases", project="Acme")[0]["name"] == name
    assert call(ctx, "session_waits_for_database", sessionId=chat) is None
    assert call(ctx, "odoo_progress", sessionId=chat) is None
    assert call(ctx, "database_projects") == {name: "Acme"}
    call(ctx, "set_session_database", sessionId=chat, database=None)
    assert ctx.workspace.session(chat).database is None
