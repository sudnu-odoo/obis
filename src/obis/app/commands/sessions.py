"""Sessions: creating, moving and changing them, their drawing and search."""

from pydantic import BaseModel

from obis.app.context import AppContext
from obis.app.registry import CommandError, command
from obis.core.providers import Provider
from obis.core.running import Reservation
from obis.core.search import SearchHit, search
from obis.core.transcript import TranscriptEntry
from obis.core.workspace import Access, Hosting, SessionMeta

SEARCH_LIMIT = 30


class SessionData(BaseModel):
    meta: SessionMeta
    scene: str
    """The `.excalidraw` JSON, as stored."""
    transcript: list[TranscriptEntry]


def reserve_session(ctx: AppContext, session_id: str, busy: str) -> Reservation:
    """Keep a turn from starting while a command changes the session."""
    reservation = ctx.assistants.running.reserve([session_id])
    if reservation is None:
        raise CommandError(busy)
    return reservation


@command()
def create_session(ctx: AppContext, project: str, title: str) -> SessionMeta:
    return ctx.workspace.create_session(project, title, Provider.CLAUDE)


@command()
def move_session(ctx: AppContext, session_id: str, project: str) -> None:
    """Put a session in another project ("" = none). Its files stay where they are."""
    with reserve_session(ctx, session_id, "Stop the assistant before moving this session."):
        ctx.workspace.move_session(session_id, project)


@command()
def pin_session(ctx: AppContext, session_id: str, pinned: bool) -> None:
    ctx.workspace.pin_session(session_id, pinned)


@command()
def rename_session(ctx: AppContext, session_id: str, title: str) -> SessionMeta:
    with reserve_session(ctx, session_id, "Stop the assistant before renaming this session."):
        return ctx.workspace.rename_session(session_id, title)


@command()
def delete_session(ctx: AppContext, session_id: str) -> None:
    with reserve_session(ctx, session_id, "Stop the assistant before deleting this session."):
        ctx.workspace.delete_session(session_id)


@command()
def restore_session(ctx: AppContext, session_id: str) -> None:
    """Undo the last `delete_session`."""
    ctx.workspace.restore_session(session_id)


@command()
def load_session(ctx: AppContext, session_id: str) -> SessionData:
    workspace = ctx.workspace
    return SessionData(
        meta=workspace.session(session_id),
        scene=workspace.read_scene(session_id),
        transcript=workspace.read_transcript(session_id),
    )


@command()
def load_scene(ctx: AppContext, session_id: str) -> str:
    return ctx.workspace.read_scene(session_id)


@command()
def save_scene(ctx: AppContext, session_id: str, scene: str) -> None:
    ctx.workspace.write_scene(session_id, scene)


@command()
def search_sessions(ctx: AppContext, query: str) -> list[SearchHit]:
    """Sessions matching a search, by title and by what was said in them (Ctrl+K)."""
    return search(ctx.workspace, query, SEARCH_LIMIT)


@command()
def set_session_hosting(ctx: AppContext, session_id: str, hosting: Hosting | None) -> None:
    """Set where the client's Odoo runs for this session ("online" or "sh")."""
    ctx.workspace.set_hosting(session_id, hosting)


@command()
def set_session_version(ctx: AppContext, session_id: str, version: str | None) -> None:
    """Set the client's Odoo version for this session (e.g. "19.0", "saas-19.2")."""
    ctx.workspace.set_version(session_id, version)


@command()
def set_session_access(ctx: AppContext, session_id: str, access: Access) -> None:
    """Choose what the AI may do on the session's database."""
    ctx.workspace.set_access(session_id, access)
