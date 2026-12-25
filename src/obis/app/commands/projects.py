"""Projects: the sidebar's groups, and each project's context and files."""

import base64
from pathlib import Path

from obis import spreadsheet
from obis.app.context import AppContext
from obis.app.registry import CommandError, command
from obis.core import project_context, project_databases
from obis.core.project_context import (
    ContextFile,
    ContextModule,
    FileContent,
    ModuleFolder,
    ProjectContext,
    ProjectOverview,
)
from obis.core.running import Reservation
from obis.core.workspace import ProjectInfo
from obis.runtime.models import CamelModel
from obis.spreadsheet import CellEdit


class SpreadsheetFile(CamelModel):
    """A spreadsheet for the side panel."""

    version: str
    """Changes whenever the file does."""
    contents: str
    """The .xlsx file, in base64."""


@command()
def list_projects(ctx: AppContext) -> list[ProjectInfo]:
    return ctx.workspace.list()


@command()
def create_project(ctx: AppContext, name: str) -> None:
    ctx.workspace.create_project(name)


@command()
def pin_project(ctx: AppContext, project: str, pinned: bool) -> None:
    ctx.workspace.pin_project(project, pinned)


@command()
def delete_project(ctx: AppContext, project: str) -> None:
    """Delete a project with its sessions and databases; refused while one of its
    sessions is running."""
    with _reserve_sessions(ctx, project, "Stop the assistant before deleting this project."):
        project_databases.delete_project(ctx.workspace, project, ctx.runtime)


@command()
def rename_project(ctx: AppContext, project: str, name: str) -> None:
    """Refused while one of its sessions is running, since the assistant works in the
    session's folder."""
    with _reserve_sessions(ctx, project, "Stop the assistant before renaming this project."):
        ctx.workspace.rename_project(project, name)


def _reserve_sessions(ctx: AppContext, project: str, busy: str) -> Reservation:
    found = next((p for p in ctx.workspace.list() if p.name == project), None)
    ids = [s.id for s in found.sessions] if found else []
    reservation = ctx.assistants.running.reserve(ids)
    if reservation is None:
        raise CommandError(busy)
    return reservation


@command()
def set_project_description(ctx: AppContext, project: str, text: str) -> None:
    project_context.set_description(ctx.workspace, project, text)


@command("project_context")
def read_project_context(ctx: AppContext, project: str) -> ProjectContext:
    return project_context.read(ctx.workspace, project)


@command()
def set_project_instructions(ctx: AppContext, project: str, text: str) -> None:
    project_context.set_instructions(ctx.workspace, project, text)


@command()
def add_project_file(ctx: AppContext, project: str, path: Path) -> ContextFile:
    return project_context.add_file(ctx.workspace, project, path)


@command()
def launch_project_file(
    ctx: AppContext,
    project: str,
    name: str,
    session_id: str | None = None,
    output: bool | None = None,
) -> None:
    """Open a project file (or a session's, with `session_id`) in the computer's
    default app."""
    path = project_context.file_path(ctx.workspace, project, session_id, bool(output), name)
    ctx.desktop.open_url(path.as_uri())


@command()
def project_file_preview(ctx: AppContext, project: str, name: str) -> str | None:
    """A thumbnail of a project file as a data URL, when it is a picture or a PDF."""
    return project_context.file_preview(ctx.workspace, project, name)


@command()
def remove_project_file(ctx: AppContext, project: str, name: str) -> None:
    project_context.remove_file(ctx.workspace, project, name)


@command()
def import_project_modules(ctx: AppContext, project: str, path: Path) -> list[ContextModule]:
    """Add the client's custom modules from a folder, without customer records."""
    return project_context.import_modules(ctx.workspace, project, path)


@command()
def import_project_studio(ctx: AppContext, project: str, path: Path) -> list[ContextModule]:
    """Import the client's Studio export; it replaces the previous one."""
    return project_context.import_studio(ctx.workspace, project, path)


@command()
def forget_project_memory(ctx: AppContext, project: str, line: str) -> None:
    """Remove one line of the project's memory (the assistant writes it)."""
    project_context.forget_memory(ctx.workspace, project, line)


@command()
def add_project_module_folder(ctx: AppContext, project: str, path: Path) -> ModuleFolder:
    """Link a folder of the client's modules (an Odoo.sh repository)."""
    return project_context.add_module_folder(ctx.workspace, project, path)


@command()
def remove_project_module_folder(ctx: AppContext, project: str, path: str) -> None:
    project_context.remove_module_folder(ctx.workspace, project, path)


@command()
def leave_out_project_module(ctx: AppContext, project: str, path: str, module: str) -> None:
    project_context.leave_out_module(ctx.workspace, project, path, module)


@command()
def project_overview(ctx: AppContext, project: str) -> ProjectOverview:
    return project_context.overview(ctx.workspace, project)


@command()
def session_results(ctx: AppContext, session_id: str) -> ProjectOverview:
    """The drawing and files of one session, for those outside a project."""
    return project_context.session_results(ctx.workspace, session_id)


@command()
def open_project_file(
    ctx: AppContext,
    project: str,
    name: str,
    session_id: str | None = None,
    output: bool | None = None,
) -> FileContent:
    """A project's file, or a session's (`session_id`), for the viewer."""
    return project_context.open_file(ctx.workspace, project, session_id, bool(output), name)


@command()
def open_spreadsheet(
    ctx: AppContext, project: str, name: str, session_id: str | None, output: bool
) -> SpreadsheetFile:
    path = project_context.file_path(ctx.workspace, project, session_id, output, name)
    version = spreadsheet.version_of(path)
    return SpreadsheetFile(version=version, contents=base64.b64encode(path.read_bytes()).decode())


@command()
def spreadsheet_version(
    ctx: AppContext, project: str, name: str, session_id: str | None, output: bool
) -> str:
    """Tells the panel when the AI, or another program, changed the file."""
    path = project_context.file_path(ctx.workspace, project, session_id, output, name)
    return spreadsheet.version_of(path)


@command()
def edit_spreadsheet(  # noqa: PLR0917 - the names are the command's arguments
    ctx: AppContext,
    project: str,
    name: str,
    session_id: str | None,
    output: bool,
    version: str,
    edits: list[CellEdit],
    results: list[CellEdit],
) -> str | None:
    """Save cells typed in the panel; None when the file changed in the meantime."""
    path = project_context.file_path(ctx.workspace, project, session_id, output, name)
    return spreadsheet.edit_cells(path, version, edits, results)


@command()
def remove_project_module(ctx: AppContext, project: str, name: str) -> None:
    project_context.remove_module(ctx.workspace, project, name)
