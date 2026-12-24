"""A project's databases, and the database each chat runs on."""

from pathlib import Path

from obis.app.commands.sessions import reserve_session
from obis.app.context import AppContext
from obis.app.registry import command
from obis.core import project_databases
from obis.core.project_databases import NewProjectDatabase, ProjectDatabase, VersionGuess


@command("project_databases")
def list_project_databases(ctx: AppContext, project: str) -> list[ProjectDatabase]:
    return project_databases.list_databases(ctx.workspace, project, ctx.runtime)


@command()
def delete_project_database(ctx: AppContext, project: str, database: str) -> None:
    project_databases.delete(ctx.workspace, project, database, ctx.runtime)


@command()
def create_project_database(ctx: AppContext, project: str, database: NewProjectDatabase) -> str:
    return project_databases.create(ctx.workspace, project, database, ctx.runtime)


@command()
def set_default_project_database(ctx: AppContext, project: str, database: str) -> None:
    project_databases.set_default(ctx.workspace, project, database)


@command()
def install_project_customization(
    ctx: AppContext, project: str, databases: list[str], customization: str
) -> None:
    project_databases.install_on(ctx.workspace, project, databases, customization, ctx.runtime)


@command()
def database_projects(ctx: AppContext) -> dict[str, str]:
    return project_databases.owners(ctx.workspace)


@command()
def own_database_customizations(ctx: AppContext, database: str) -> str:
    return project_databases.own_customizations(ctx.workspace, database)


@command()
def install_project_modules(ctx: AppContext, project: str) -> None:
    project_databases.install_on_all(ctx.workspace, project, ctx.runtime)


@command()
def client_modules_version(ctx: AppContext, project: str) -> VersionGuess:
    return project_databases.client_modules_version(ctx.workspace, project)


@command()
def set_session_database(ctx: AppContext, session_id: str, database: str | None = None) -> None:
    busy = "Wait until the assistant has finished to change the database."
    with reserve_session(ctx, session_id, busy):
        project_databases.use_database(ctx.workspace, session_id, database, ctx.runtime)


@command()
def odoo_progress(ctx: AppContext, session_id: str) -> str | None:
    return _read(ctx.workspace.session_dir(session_id) / project_databases.PROGRESS_FILE)


@command()
def session_waits_for_database(ctx: AppContext, session_id: str) -> str | None:
    folder = ctx.workspace.session_dir(session_id)
    return _read(folder / project_databases.NEEDS_DATABASE_FILE)


@command()
def create_session_database(ctx: AppContext, session_id: str, version: str) -> str:
    """Can take minutes; progress goes where `odoo_progress` reads it."""
    folder = ctx.workspace.session_dir(session_id)
    progress_file = folder / project_databases.PROGRESS_FILE
    try:
        name = project_databases.create_session_database(
            ctx.workspace,
            session_id,
            ctx.runtime,
            version,
            ctx.settings.load().demo_data,
            progress=lambda step: progress_file.write_text(str(step)),
        )
    finally:
        progress_file.unlink(missing_ok=True)
    (folder / project_databases.NEEDS_DATABASE_FILE).unlink(missing_ok=True)
    return name


def _read(path: Path) -> str | None:
    try:
        return path.read_text()
    except OSError:
        return None
