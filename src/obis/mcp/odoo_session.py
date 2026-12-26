"""The session's local Odoo for the tools: its database, screenshots taken on it and the
knowledge graph of its version."""

import asyncio
import contextlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from obis.core.chat import named_version
from obis.core.fsutil import write_atomic
from obis.core.project_databases import (
    NEEDS_DATABASE_FILE,
    PROGRESS_FILE,
    NoDatabaseYet,
    Progress,
    create_session_database,
    database_for_odoo,
    database_in_use,
)
from obis.core.transcript import User
from obis.core.workspace import Workspace
from obis.runtime.databases import session_database
from obis.runtime.errors import OdooError

from . import browser, graph, read_ahead, register
from .customizations import Customizations
from .errors import ToolError
from .knowledge import Index, Search, Wanted
from .shots import Capture, Prepare, Shot, ShotScenario, Viewport, elements_to_json

if TYPE_CHECKING:
    from obis.runtime.runtime import Running, Runtime

SCREENSHOTS = "screenshots"
DEFAULT_VERSION = "19.0"


@dataclass(frozen=True, slots=True)
class Page:
    """A page to take: as the assistant asked for it, and what spec_build adds."""

    page: str
    name: str
    width: int | None = None
    height: int | None = None
    scenario: ShotScenario | None = None
    """Set by spec_build from a screen's scenario."""
    hide_chatter: bool = False
    """Set by spec_build when no note points into the chatter."""
    want: tuple[str, ...] = field(default=())
    look_at: tuple[str, ...] = ()
    """Set by spec_build: fields the screen's notes point at, whose tab is opened."""
    tab: str | None = None
    """Set by spec_build: only this tab of the form is taken."""
    model: str | None = None
    """Set by spec_build: the model the screen shows."""


@dataclass(frozen=True, slots=True)
class Taken:
    """One page taken: its file stem in `screenshots/`, how it was asked and what it shows."""

    stem: str
    shot: Shot
    capture: Capture


@dataclass(frozen=True, slots=True)
class Shooting:
    """Screenshots taken on the session's database for one call."""

    version: str
    database: str
    chosen: bool
    """The user chose the database (else it was picked for the version)."""
    taken: list[Taken]

    def failures(self) -> list[str]:
        """The pages there is no picture of, and why."""
        return [f"{t.shot.out.stem}: {t.capture.failed}" for t in self.taken if t.capture.failed]

    def source(self) -> str:
        """Where the screenshots come from, for the answer."""
        whose = (
            "the session's database, chosen by the user"
            if self.chosen
            else "a database of that version, picked automatically"
        )
        return f"Odoo {self.version} ({whose}: {self.database})"


def session_version(session_dir: Path) -> str | None:
    """The Odoo version the user chose for the session (in its `session.json`)."""
    try:
        meta = json.loads((session_dir / "session.json").read_text())
    except (OSError, ValueError):
        return None
    version = meta.get("version") if isinstance(meta, dict) else None
    return version if isinstance(version, str) else None


def latest_request(session_dir: Path) -> str:
    """The longest of the person's messages in the chat: what they asked to draw, rather than
    the short ones after it. Empty outside a project chat."""
    try:
        entries = Workspace(session_dir.parent.parent).read_transcript(session_dir.name)
    except (ValueError, OSError):
        return ""
    return max((e.text for e in entries if isinstance(e, User)), key=len, default="")


def file_stem(name: str) -> str:
    """A safe file name: lowercase letters, digits and underscores only."""
    stem = ""
    for c in name.strip().lower():
        if c.isascii() and c.isalnum():
            stem += c
        elif stem and not stem.endswith("_"):
            stem += "_"
    stem = stem.rstrip("_")[:60]
    if not stem:
        raise ToolError('Give the screenshot a name, like "sales_order_form".')
    return stem


class OdooAccess:
    """The Odoo part of the `DiagramServer`."""

    session_dir: Path
    runtime: "Runtime | None"
    demo_data: bool
    graphs: graph.Cache
    indexes: dict[str, Index]
    customizations: Customizations | None

    async def odoo(self, version: str, modules: Sequence[str]) -> tuple["Running", str, bool]:
        """The session's Odoo, started if needed: its database (the one the user chose,
        else the project's), the version it runs and whether the user chose it. Without
        one, it is made in the version the user named in a message; when they named none,
        the app is told to ask for it. A protected database is used as it is."""
        runtime = self.runtime
        if runtime is None:
            raise ToolError(
                "Odoo screenshots are not available: the local Odoo runtime is not set up."
            )
        asked = session_version(self.session_dir) or version
        return await asyncio.to_thread(
            _start_odoo, self.session_dir, runtime, asked, modules, self.demo_data
        )

    async def shoot(
        self,
        version: str,
        modules: Sequence[str],
        pages: Sequence[Page],
        prepare: Prepare | None,
    ) -> Shooting:
        """Take the pages on the session's database (started if needed) and save each PNG
        with the map of what is on it."""
        if not pages:
            raise ToolError("Give at least one page.")
        files = _stems(pages)
        running, version, chosen = await self.odoo(version, modules)
        self._check_changes_allowed(running.database, prepare, pages)
        (self.session_dir / SCREENSHOTS).mkdir(parents=True, exist_ok=True)
        shots = [self._shot(page, stem) for page, stem in zip(pages, files, strict=True)]
        captures = await browser.screenshots_prepared(running.url(), shots, prepare)
        taken = [
            Taken(stem, shot, capture)
            for shot, stem, capture in zip(shots, files, captures, strict=True)
        ]
        await asyncio.to_thread(self._save_maps, taken)
        return Shooting(version, running.database, chosen, taken)

    def _check_changes_allowed(
        self, database: str, prepare: Prepare | None, pages: Sequence[Page]
    ) -> None:
        """A prototype, a record copy put in a state, or a clicked button changes
        records; a pop-up drawn over the page does not."""
        changes_records = prepare is not None or any(
            p.scenario is not None and (p.scenario.setup is not None or bool(p.scenario.clicks))
            for p in pages
        )
        changes_records = changes_records or bool(register.to_open(p.page for p in pages))
        if changes_records and self._runtime().is_protected(database):
            raise ToolError(
                "The person wants this database kept as it is: no prototype or records in a given "
                "state. Take the screens as they are, or say that another database is needed."
            )

    def _shot(self, page: Page, stem: str) -> Shot:
        width = page.width if page.width is not None else 1440
        height = page.height if page.height is not None else 900
        return Shot(
            page=page.page,
            out=self.session_dir / SCREENSHOTS / f"{stem}.png",
            viewport=Viewport(_clamp(width, 320, 3840), _clamp(height, 240, 2160)),
            scenario=page.scenario,
            hide_chatter=page.hide_chatter,
            want=page.want,
            look_at=page.look_at,
            tab=page.tab,
            model=page.model,
        )

    def _save_maps(self, taken: Sequence[Taken]) -> None:
        for t in taken:
            path = self.session_dir / SCREENSHOTS / f"{t.stem}.json"
            write_atomic(path, elements_to_json(t.capture.map))

    def asked_version(self, version: str | None) -> str:
        """`version`, or the session's when left out."""
        wanted = version or session_version(self.session_dir)
        if wanted is None:
            raise ToolError('Which Odoo version? Give it, e.g. "19.0".')
        return wanted

    async def graph(self, version: str | None) -> Any:
        """The knowledge graph of `version` (the session's when left out), built from its
        source the first time and parsed once per server."""
        wanted = self.asked_version(version)

        def load() -> Any:
            return self.graphs.get(read_ahead.graph_file(self._runtime(), wanted))

        return await asyncio.to_thread(load)

    async def knowledge(self, version: str) -> Index:
        """The labels and the code of `version`, indexed from its source when needed."""

        def load() -> Index:
            return Index.open(read_ahead.knowledge_file(self._runtime(), version))

        if version not in self.indexes:
            self.indexes[version] = await asyncio.to_thread(load)
        return self.indexes[version]

    def customizations_text(self, wanted: Wanted) -> str:
        """What the session's own database already has on the subject; empty without one."""
        if self.runtime is None:
            return ""
        try:
            database = _database_in_use(self.session_dir, self.runtime)
            if database is None:
                return ""
            if self.customizations is None:
                self.customizations = Customizations(self.runtime, database)
            return self.customizations.text([Search(wanted.screen_words), *wanted.searches])
        except (OdooError, OSError, ValueError) as error:
            return (
                f"CLIENT'S OWN SETUP could not be read ({error}). Say that custom modules and "
                "Studio fields were not checked."
            )

    def _runtime(self) -> "Runtime":
        if self.runtime is None:
            raise ToolError(
                "The Odoo source is not available: the local Odoo runtime is not set up."
            )
        return self.runtime


def _database_in_use(session_dir: Path, runtime: "Runtime") -> str | None:
    try:
        return database_in_use(Workspace(session_dir.parent.parent), session_dir.name, runtime)
    except ValueError:
        # Not a chat of the workspace: only what its folder says.
        return session_database(session_dir)


def _stems(pages: Sequence[Page]) -> list[str]:
    files: list[str] = []
    for page in pages:
        stem = file_stem(page.name)
        if stem in files:
            raise ToolError(
                f'Screen names "{page.name}" and another one give the same file name: rename one.'
            )
        files.append(stem)
    return files


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _start_odoo(
    session_dir: Path, runtime: "Runtime", asked: str, modules: Sequence[str], demo_data: bool
) -> tuple["Running", str, bool]:
    def existing(name: str | None) -> str | None:
        if name is None:
            return None
        try:
            return name if name in runtime.databases() else None
        except (OdooError, OSError):
            return None

    database = project_database(session_dir, runtime, demo_data, modules) or existing(
        session_database(session_dir)
    )
    if database is None:
        with contextlib.suppress(OSError):
            (session_dir / NEEDS_DATABASE_FILE).write_text(asked)
        raise NoDatabaseYet()
    info = runtime.database_info(database)
    runtime.install_missing(database, list(modules))
    version = info.version or asked
    with contextlib.suppress(OdooError, OSError):
        runtime.touch_database(database)
    return runtime.ensure_running(version, database), version, True


def project_database(
    session_dir: Path, runtime: "Runtime", demo_data: bool, apps: Sequence[str] = ()
) -> str | None:
    """In a project chat, the project's database for it, made (with `apps`) when needed;
    `None` outside projects, or when only the user can say in which version. A chat
    folder sits at `<workspace>/<project folder>/<chat id>`."""
    chat = session_dir.name
    root = session_dir.parent.parent
    if not chat or root == session_dir.parent:
        return None
    ws = Workspace(root)
    try:
        ws.project_of(chat)
    except (ValueError, OSError):
        return None
    progress_file = session_dir / PROGRESS_FILE

    def progress(p: object) -> None:
        with contextlib.suppress(OSError):
            progress_file.write_text(str(p))

    try:
        return database_for_odoo(ws, chat, runtime, progress)
    except NoDatabaseYet:
        return _database_named_in_chat(ws, chat, runtime, demo_data, apps=apps, progress=progress)
    finally:
        progress_file.unlink(missing_ok=True)


def _database_named_in_chat(
    ws: Workspace,
    chat: str,
    runtime: "Runtime",
    demo_data: bool,
    *,
    apps: Sequence[str],
    progress: Progress,
) -> str | None:
    """A database in the version the user named, when this computer has it."""
    version = named_version(ws, chat)
    if version is None or version not in runtime.ready_versions():
        return None
    return create_session_database(
        ws, chat, runtime, version, demo_data, apps=apps, progress=progress
    )
