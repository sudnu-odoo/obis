"""Projects and sessions on disk:

```text
<root>/<Project>/<session-id>/
    session.json  spec.excalidraw  transcript.jsonl  screenshots/
```
Session folders are named by id so renaming a session never moves files.

A session's folder never moves either, as the assistants find a conversation
again by the folder it ran in. So sessions without a project live in
`<root>/.sessions/`, and moving a session to another project only writes the
project's name in its `project` file. A deleted project whose folder still
holds sessions moved elsewhere keeps the folder, marked `.removed`.
"""

from __future__ import annotations

import builtins
import contextlib
import json
import os
import shutil
import time
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, SerializerFunctionWrapHandler, ValidationError, model_serializer

from obis.core.fsutil import write_atomic
from obis.core.providers import Provider
from obis.core.transcript import TRANSCRIPT_ENTRY, TranscriptEntry
from obis.runtime.version import parse_or_none

META = "session.json"
SCENE = "spec.excalidraw"
TRANSCRIPT = "transcript.jsonl"
SCREENSHOTS = "screenshots"
LOOSE = ".sessions"
"""Where sessions without a project are created."""
MEMBER = "project"
"""In a session folder: the project it belongs to ("" = none), when it was moved."""
REMOVED = ".removed"
"""In a project folder: the project was deleted (its folder only holds others' sessions)."""
DELETED = ".deleted"
"""In a session folder: the session was deleted, and can still be brought back."""
PINNED = ".pinned"
DATABASE_FILE = "odoo.json"
"""In a session folder: the database its screenshots use, also written by the screenshot tool."""
DATABASE_OWNER = ".databases/"
"""Prefix of the owner name under which a database outside projects keeps its
client modules and Studio customizations."""

_NO_SESSION = "This session no longer exists."

Hosting = Literal["online", "sh"]
"""Where a client's Odoo runs: Odoo Online or Odoo.sh."""

Access = Literal["askFirst", "auto", "readOnly"]
"""What the AI may do on a session's database. The AI's Odoo tools read it from
`session.json` on every call and refuse what it does not allow."""


class PausedConversation(BaseModel):
    """An AI's conversation in a session while another AI answers."""

    started: bool
    conversation_id: str | None = None
    seen: int
    """How many transcript entries it had seen when the session left it."""


class ContextUse(BaseModel):
    """How full the conversation with the assistant is."""

    tokens: int
    window: int | None = None
    """What fits in it; None until an answer told."""


class SessionMeta(BaseModel):
    id: str
    title: str
    provider: Provider
    created_at: int
    """Unix time in milliseconds."""
    updated_at: int
    started: bool
    """True once the AI CLI has a conversation for this session (later turns resume it)."""
    conversation_id: str | None = None
    """The provider's own conversation id, for CLIs that pick it themselves (Antigravity)."""
    database: str | None = None
    """The local Odoo database the session's screenshots use (None = Auto). Read from
    its own file, never from `session.json`."""
    hosting: Hosting | None = None
    version: str | None = None
    """The Odoo version it is about (its database's, once chosen), e.g. "saas-19.2"."""
    pinned: bool | None = None
    access: Access = "auto"
    paused: dict[Provider, PausedConversation] = {}
    """The conversations of the other AIs this session used, to resume one later."""
    context: ContextUse | None = None

    @model_serializer(mode="wrap")
    def _leave_out_empty(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.pinned is None:
            data.pop("pinned", None)
        if not self.paused:
            data.pop("paused", None)
        if self.context is None:
            data.pop("context", None)
        return data


class ProjectInfo(BaseModel):
    name: str
    pinned: bool | None = None
    """Pinned at the top of the sidebar."""
    sessions: list[SessionMeta]
    """Most recently updated first."""


class Workspace:
    def __init__(self, root: Path) -> None:
        self._root = Path(root)
        # Session id -> its folder, as last seen: checked before use, so a stale
        # entry only costs the full search it saves.
        self._known: dict[str, str] = {}

    @property
    def root(self) -> Path:
        return self._root

    def list(self) -> list[ProjectInfo]:
        """All projects sorted by name, after the sessions without a project (named "",
        only when there are some); creates the root folder on first use."""
        self._root.mkdir(parents=True, exist_ok=True)
        projects = {p.name: p for p in self._listed_projects()}
        loose: list[SessionMeta] = []
        for folder, project in self._session_folders():
            try:
                meta = _read_meta(folder)
            except (OSError, ValueError):
                continue
            owner = projects.get(project)
            (owner.sessions if owner else loose).append(meta)
        ordered = sorted(projects.values(), key=lambda p: p.name.lower())
        for p in ordered:
            p.sessions.sort(key=lambda s: s.updated_at, reverse=True)
        if loose:
            loose.sort(key=lambda s: s.updated_at, reverse=True)
            ordered.insert(0, ProjectInfo(name="", sessions=loose))
        return ordered

    def _listed_projects(self) -> Iterable[ProjectInfo]:
        with os.scandir(self._root) as entries:
            for entry in entries:
                if not (entry.is_dir() and _is_valid_name(entry.name)):
                    continue
                folder = Path(entry.path)
                if not (folder / REMOVED).exists():
                    pinned = True if (folder / PINNED).exists() else None
                    yield ProjectInfo(name=entry.name, pinned=pinned, sessions=[])

    def _session_folders(self) -> builtins.list[tuple[str, str]]:
        """Every session folder, with the project it belongs to ("" = none)."""
        return [f for f in self._stored_folders() if not _is_deleted(f[0])]

    def _stored_folders(self) -> builtins.list[tuple[str, str]]:
        """`_session_folders`, with those of deleted sessions still on disk. Plain
        string paths: this runs for every session each time the sidebar is listed."""
        found: list[tuple[str, str]] = []
        with os.scandir(self._root) as folders:
            for folder in folders:
                if not folder.is_dir():
                    continue
                with os.scandir(folder.path) as entries:
                    for entry in entries:
                        if entry.is_dir() and os.path.isfile(os.path.join(entry.path, META)):
                            self._known[entry.name] = entry.path
                            found.append((entry.path, _member_of(entry.path, folder.name)))
        return found

    def pin_session(self, id: str, pinned: bool) -> None:
        """Pin a session at the top of the sidebar, or unpin it. Not a change to the
        session: its place among the recent ones stays."""
        folder = self.session_dir(id)
        meta = _read_meta(folder)
        meta.pinned = True if pinned else None
        _write_meta(folder, meta)

    def pin_project(self, project: str, pinned: bool) -> None:
        mark = self.project_dir(project) / PINNED
        if pinned:
            write_atomic(mark, b"")
        else:
            mark.unlink(missing_ok=True)

    def move_session(self, id: str, project: str) -> None:
        """Put a session in another project ("" = none). Its folder stays where it is."""
        folder = self.session_dir(id)
        project = project.strip()
        if project:
            self.project_dir(project)
        write_atomic(folder / MEMBER, project)

    def delete_project(self, project: str) -> None:
        """Delete a project with its sessions. Sessions moved out of it are kept.

        The project is marked removed first, so a failure part way never leaves a
        half-deleted project in the list; every session that can be deleted is."""
        folder = self.project_dir(project)
        write_atomic(folder / REMOVED, b"")
        left: list[str] = []
        for session, member in self._stored_folders():
            if member == project.strip():
                _remove_tree(Path(session), left)
        try:
            (folder / PINNED).unlink(missing_ok=True)
        except OSError as error:
            left.append(f"{folder / PINNED}: {error}")
        # A folder with leftovers stays, marked removed, so the person can see them.
        if not left and not any((child / META).is_file() for child in folder.iterdir()):
            _remove_tree(folder, left)
        if left:
            raise ValueError(
                f"The project was deleted, but some files could not be: {'; '.join(left)}"
            )

    def create_project(self, name: str) -> None:
        name = _validate_name(name)
        folder = self._root / name
        if (folder / REMOVED).exists():
            (folder / REMOVED).unlink()
            return
        if folder.exists():
            raise ValueError(f'A project named "{name}" already exists.')
        folder.mkdir(parents=True)

    def rename_project(self, project: str, new_name: str) -> None:
        """Rename a project, keeping its sessions, files and databases: sessions in
        its folder move with it, and those moved in from elsewhere follow."""
        folder = self.project_dir(project)
        new_name = _validate_name(new_name)
        if new_name == project.strip():
            return
        target = self._root / new_name
        if target.exists():
            raise ValueError(f'A project named "{new_name}" already exists.')
        members = [
            Path(session)
            for session, member in self._stored_folders()
            if member == project.strip() and os.path.isfile(os.path.join(session, MEMBER))
        ]
        folder.rename(target)
        self._known.clear()
        for session in members:
            # Sessions inside the renamed folder moved with it.
            now_in = (
                target / session.relative_to(folder) if session.is_relative_to(folder) else session
            )
            write_atomic(now_in / MEMBER, new_name)

    def create_session(self, project: str, title: str, provider: Provider) -> SessionMeta:
        parent = self._root / LOOSE if not project.strip() else self.project_dir(project)
        now = _now_ms()
        meta = SessionMeta(
            id=str(uuid.uuid4()),
            title=_validate_title(title),
            provider=provider,
            created_at=now,
            updated_at=now,
            started=False,
        )
        folder = parent / meta.id
        (folder / SCREENSHOTS).mkdir(parents=True)
        write_atomic(folder / SCENE, _empty_scene())
        _write_meta(folder, meta)
        return meta

    def session(self, id: str) -> SessionMeta:
        return _read_meta(self.session_dir(id))

    def session_dir(self, id: str) -> Path:
        """Folder of an existing session, found by its id (a session moved to another
        project keeps its folder). Rejects ids that could escape the root."""
        folder = self._stored_dir(id)
        if _is_deleted(folder):
            raise ValueError(_NO_SESSION)
        return folder

    def _stored_dir(self, id: str) -> Path:
        """`session_dir`, also for a deleted session still on disk."""
        try:
            id = str(uuid.UUID(id))
        except ValueError:
            raise ValueError("Invalid session id.") from None
        known = self._known.get(id)
        if known is not None and os.path.isfile(os.path.join(known, META)):
            return Path(known)
        try:
            folders = list(os.scandir(self._root))
        except OSError:
            raise ValueError(_NO_SESSION) from None
        for folder in folders:
            candidate = os.path.join(folder.path, id)
            if os.path.isfile(os.path.join(candidate, META)):
                self._known[id] = candidate
                return Path(candidate)
        raise ValueError(_NO_SESSION)

    def project_of(self, id: str) -> str:
        """The project a session belongs to ("" = none), wherever its folder is."""
        folder = self.session_dir(id)
        return _member_of(folder, folder.parent.name)

    def rename_session(self, id: str, title: str) -> SessionMeta:
        title = _validate_title(title)
        return self._update_meta(id, lambda m: setattr(m, "title", title))

    def delete_session(self, id: str) -> None:
        """Delete a session. `restore_session` brings it back until the next delete or
        the next start of the app: its folder stays in place until then, because the
        assistants find a conversation again by the folder it ran in."""
        folder = self.session_dir(id)
        self.purge_deleted()
        write_atomic(folder / DELETED, b"")

    def restore_session(self, id: str) -> None:
        """Bring back the session deleted last."""
        (self._stored_dir(id) / DELETED).unlink(missing_ok=True)

    def purge_deleted(self) -> None:
        """Remove deleted sessions from the disk; one that cannot be stays for next time."""
        if not self._root.is_dir():
            return
        for folder, _ in self._stored_folders():
            if _is_deleted(folder):
                shutil.rmtree(folder, ignore_errors=True)

    def mark_started(self, id: str) -> SessionMeta:
        """Record that the AI conversation exists, and bump `updated_at`."""
        return self._update_meta(id, lambda m: setattr(m, "started", True))

    def set_provider(self, id: str, provider: Provider) -> SessionMeta:
        """Tie the session to the provider answering its first message."""
        chosen = provider
        return self._update_meta(id, lambda m: setattr(m, "provider", chosen))

    def switch_provider(self, id: str, to: Provider, seen: int) -> tuple[SessionMeta, int]:
        """Let another AI answer the session from now on. The current AI's
        conversation is kept to resume later; `seen` is the transcript length it
        saw. Returns the meta and how many transcript entries the new AI has
        already seen (0 when it never answered this session)."""
        target = Provider(to)
        since = 0

        def switch(meta: SessionMeta) -> None:
            nonlocal since
            if meta.provider == target:
                return
            meta.paused[meta.provider] = PausedConversation(
                started=meta.started, conversation_id=meta.conversation_id, seen=seen
            )
            back = meta.paused.pop(target, None)
            since = back.seen if back else 0
            meta.started = back.started if back else False
            meta.conversation_id = back.conversation_id if back else None
            meta.provider = target
            meta.context = None

        meta = self._update_meta(id, switch)
        return meta, since

    def set_conversation_id(self, id: str, conversation_id: str) -> SessionMeta:
        """Remember the provider's conversation id, so later turns can resume it."""
        return self._update_meta(id, lambda m: setattr(m, "conversation_id", conversation_id))

    def set_context(self, id: str, context: ContextUse) -> SessionMeta:
        return self._update_meta(id, lambda m: setattr(m, "context", context))

    def set_hosting(self, id: str, hosting: Hosting | None) -> SessionMeta:
        return self._update_meta(id, lambda m: setattr(m, "hosting", hosting))

    def set_access(self, id: str, access: Access) -> SessionMeta:
        return self._update_meta(id, lambda m: setattr(m, "access", access))

    def set_version(self, id: str, version: str | None) -> SessionMeta:
        if version is not None and parse_or_none(version) is None:
            raise ValueError(f'"{version}" is not an Odoo version (like 19.0 or saas-19.2).')
        return self._update_meta(id, lambda m: setattr(m, "version", version))

    def set_database(self, id: str, database: str | None) -> None:
        """Choose the database for the session's screenshots (None = Auto)."""
        set_session_database(self.session_dir(id), database)

    def read_scene(self, id: str) -> str:
        return (self.session_dir(id) / SCENE).read_text()

    def write_scene(self, id: str, scene: str) -> None:
        """Replace the diagram. Must be a valid `.excalidraw` document."""
        try:
            value = json.loads(scene)
        except ValueError:
            raise ValueError("The diagram is not valid JSON.") from None
        if not isinstance(value, dict) or value.get("type") != "excalidraw":
            raise ValueError("The diagram is not an Excalidraw document.")
        write_atomic(self.session_dir(id) / SCENE, scene)

    def append_transcript(self, id: str, entries: Iterable[TranscriptEntry]) -> None:
        lines = "".join(f"{entry.model_dump_json()}\n" for entry in entries)
        with (self.session_dir(id) / TRANSCRIPT).open("a") as file:
            file.write(lines)

    def read_transcript(self, id: str) -> builtins.list[TranscriptEntry]:
        """Unreadable lines are skipped so one bad line never hides a whole chat."""
        entries: list[TranscriptEntry] = []
        for line in self.transcript_text(id).splitlines():
            with contextlib.suppress(ValidationError):
                entries.append(TRANSCRIPT_ENTRY.validate_json(line))
        return entries

    def transcript_text(self, id: str) -> str:
        """The session's `transcript.jsonl` as stored, one JSON entry a line."""
        try:
            return (self.session_dir(id) / TRANSCRIPT).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def project_dir(self, project: str) -> Path:
        if project.startswith(DATABASE_OWNER):
            # A database outside projects keeps its customizations like a
            # project would, in a hidden folder that is never listed.
            database = _validate_name(project.removeprefix(DATABASE_OWNER))
            folder = self._root / ".databases" / database
            folder.mkdir(parents=True, exist_ok=True)
            return folder
        folder = self._root / _validate_name(project)
        if not folder.is_dir() or (folder / REMOVED).exists():
            raise ValueError(f'The project "{project}" does not exist.')
        return folder

    def _update_meta(self, id: str, change: Callable[[SessionMeta], None]) -> SessionMeta:
        folder = self.session_dir(id)
        meta = _read_meta(folder)
        change(meta)
        meta.updated_at = max(_now_ms(), meta.updated_at + 1)
        _write_meta(folder, meta)
        return meta


def session_access(session_dir: Path) -> Access:
    """The access of the session in `session_dir`; Auto when it is not set."""
    try:
        value = json.loads((session_dir / META).read_text()).get("access")
    except (OSError, ValueError, AttributeError):
        return "auto"
    return value if value in ("askFirst", "auto", "readOnly") else "auto"


def session_database(session_dir: Path | str) -> str | None:
    """The database the session's screenshots use; None = Auto."""
    try:
        with open(os.path.join(session_dir, DATABASE_FILE), "rb") as file:
            value = json.loads(file.read())
    except (OSError, ValueError):
        return None
    database = value.get("database") if isinstance(value, dict) else None
    return database if isinstance(database, str) else None


def set_session_database(session_dir: Path, database: str | None) -> None:
    """Choose the session's database (None = Auto)."""
    path = session_dir / DATABASE_FILE
    if database is None:
        path.unlink(missing_ok=True)
    else:
        write_atomic(path, json.dumps({"database": database}, separators=(",", ":")))


def _member_of(session: Path | str, folder: str) -> str:
    """The project of the session in `session`, inside the folder named `folder`."""
    try:
        with open(os.path.join(session, MEMBER), encoding="utf-8") as file:
            return file.read().strip()
    except (OSError, UnicodeDecodeError):
        return "" if folder == LOOSE else folder


def _is_deleted(session: Path | str) -> bool:
    return os.path.exists(os.path.join(session, DELETED))


def _is_valid_name(name: str) -> bool:
    try:
        _validate_name(name)
    except ValueError:
        return False
    return True


def _validate_name(name: str) -> str:
    """Project names become folder names: keep them to one safe path component."""
    name = name.strip()
    if not name:
        raise ValueError("The name cannot be empty.")
    if name.startswith("."):
        raise ValueError("The name cannot start with a dot.")
    if any(c in name for c in "/\\\0"):
        raise ValueError("The name cannot contain / or \\.")
    return name


def _validate_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise ValueError("The title cannot be empty.")
    return title


def _read_meta(folder: Path | str) -> SessionMeta:
    with open(os.path.join(folder, META), "rb") as file:
        meta = SessionMeta.model_validate_json(file.read())
    meta.database = session_database(folder)
    return meta


def _write_meta(folder: Path, meta: SessionMeta) -> None:
    write_atomic(folder / META, meta.model_dump_json(indent=2))


def _remove_tree(folder: Path, left: list[str]) -> None:
    try:
        shutil.rmtree(folder)
    except OSError as error:
        left.append(f"{folder}: {error}")


def _empty_scene() -> str:
    return json.dumps(
        {
            "appState": {"viewBackgroundColor": "#ffffff"},
            "elements": [],
            "files": {},
            "source": "obis",
            "type": "excalidraw",
            "version": 2,
        },
        separators=(",", ":"),
    )


def _now_ms() -> int:
    return time.time_ns() // 1_000_000
