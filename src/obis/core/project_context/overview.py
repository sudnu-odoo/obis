"""Everything a project holds, for its page: each session's drawing and every file."""

import base64
import json
from pathlib import Path

from obis.core import attachments
from obis.core.project_context.context import files_dir, plain_name, read
from obis.core.workspace import SessionMeta, Workspace
from obis.runtime.models import CamelModel

OUTPUTS = "outputs"
"""The folder of a session where the AI saves the files it makes."""
SPREADSHEETS = frozenset(("xlsx", "xls", "xlsm", "ods"))
PICTURE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}
PREVIEW_LIMIT = 12 * 1024 * 1024
"""Pictures larger than this are not previewed: their thumbnail would cost more to
send than it is worth."""


class Drawing(CamelModel):
    session_id: str
    title: str
    updated_at: int
    """Unix time in milliseconds."""
    elements: int


class ProjectFile(CamelModel):
    name: str
    """The file as kept, e.g. "quotation.md"."""
    shown: str
    """As the person knows it, e.g. "quotation.pdf"."""
    session_id: str | None
    """The session it was attached in; None for the project's own files."""
    output: bool
    """Made by the AI in that session (its `outputs/` folder), not attached."""
    session_title: str | None
    bytes: int


class ProjectOverview(CamelModel):
    drawings: list[Drawing]
    files: list[ProjectFile]


class FileContent(CamelModel):
    """A file's content for the viewer: text, or a picture as a data URL."""

    text: str | None = None
    image: str | None = None


def overview(ws: Workspace, project: str) -> ProjectOverview:
    found = next((p for p in ws.list() if p.name == project), None)
    results = [session_results(ws, session.id) for session in (found.sessions if found else [])]
    own_folder = files_dir(ws, project)
    files = [
        ProjectFile(
            name=f.name,
            shown=_shown_name(own_folder / f.name, f.name),
            session_id=None,
            output=False,
            session_title=None,
            bytes=f.bytes,
        )
        for f in read(ws, project).files
    ]
    return ProjectOverview(
        drawings=[d for r in results for d in r.drawings],
        files=files + [f for r in results for f in r.files],
    )


def session_results(ws: Workspace, id: str) -> ProjectOverview:
    """One session's drawing and files, in a project or not; nothing for a session that
    is gone."""
    try:
        folder = ws.session_dir(id)
        session = ws.session(id)
    except (OSError, ValueError):
        return ProjectOverview(drawings=[], files=[])
    elements = _drawn_elements(ws, id)
    drawing = Drawing(
        session_id=id, title=session.title, updated_at=session.updated_at, elements=elements
    )
    return ProjectOverview(
        drawings=[drawing] if elements else [],
        files=_session_files(folder / attachments.FOLDER, session, output=False)
        + _session_files(folder / OUTPUTS, session, output=True),
    )


def _drawn_elements(ws: Workspace, id: str) -> int:
    try:
        elements = json.loads(ws.read_scene(id)).get("elements")
    except (OSError, ValueError, AttributeError):
        return 0
    if not isinstance(elements, list):
        return 0
    return sum(1 for e in elements if not (isinstance(e, dict) and e.get("isDeleted") is True))


def _session_files(folder: Path, session: SessionMeta, *, output: bool) -> list[ProjectFile]:
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    return [
        ProjectFile(
            name=entry.name,
            shown=entry.name if output else _shown_name(entry, entry.name),
            session_id=session.id,
            output=output,
            session_title=session.title,
            bytes=entry.stat().st_size,
        )
        for entry in entries
        if entry.is_file() and not entry.name.endswith(attachments.LAYOUT_SUFFIX)
    ]


def _shown_name(path: Path, name: str) -> str:
    """A PDF or spreadsheet kept as text starts with "# <its name>"."""
    if not name.endswith(".md"):
        return name
    try:
        with path.open(encoding="utf-8") as file:
            first = file.readline().rstrip("\r\n")
    except (OSError, UnicodeDecodeError):
        return name
    original = first.removeprefix("# ") if first.startswith("# ") else None
    if original is None or "." not in original:
        return name
    ext = original.rpartition(".")[2]
    return original if ext.lower() != "md" and " " not in ext else name


def file_path(ws: Workspace, project: str, session: str | None, output: bool, name: str) -> Path:
    """Where a project file is, or a session's when `session` is given (one the AI
    made when `output`)."""
    name = plain_name(name)
    if session is None:
        folder = files_dir(ws, project)
    else:
        folder = ws.session_dir(session) / (OUTPUTS if output else attachments.FOLDER)
    path = folder / name
    if not path.is_file():
        raise ValueError("That file is not there any more.")
    return path


def open_file(
    ws: Workspace, project: str, session: str | None, output: bool, name: str
) -> FileContent:
    """Open a project file, or a session's when `session` is given."""
    path = file_path(ws, project, session, output, name)
    ext = path.suffix.lower().removeprefix(".")
    if ext in SPREADSHEETS:
        return FileContent(text=attachments.spreadsheet_tables(path))
    if ext == "pdf":
        # The first page, wide enough to read; the whole file opens in its own app.
        page = attachments.pdf_thumbnail(path, None, 1400)
        return FileContent(image=_data_url("image/png", page))
    mime = PICTURE_TYPES.get(ext)
    if mime is not None:
        return FileContent(image=_data_url(mime, path.read_bytes()))
    try:
        return FileContent(text=path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        raise ValueError("This file is not text.") from None


def file_preview(
    ws: Workspace, project: str, name: str, tools: attachments.PdfTools | None = None
) -> str | None:
    """A small picture of a project file as a data URL: the image itself, or a PDF's
    first page. Other kinds have none."""
    path = file_path(ws, project, None, False, name)
    ext = path.suffix.lower().removeprefix(".")
    if ext == "pdf":
        return _data_url("image/png", attachments.pdf_thumbnail(path, tools, 320))
    mime = PICTURE_TYPES.get(ext)
    if mime is None or path.stat().st_size > PREVIEW_LIMIT:
        return None
    return _data_url(mime, path.read_bytes())


def _data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"
