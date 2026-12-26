"""The first-run setup: what is missing on this computer, starting the Odoo engine,
downloading Odoo in the background (progress sent as "setup-progress" events),
signing in to GitHub for Enterprise, and using folders people already have.

On the first launch the newest Odoo starts downloading by itself; other versions
are downloaded on demand.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from obis.runtime import system
from obis.runtime.errors import NoAccess, OdooError
from obis.runtime.github import GithubKey
from obis.runtime.models import CamelModel
from obis.runtime.runtime import Runtime
from obis.runtime.sources import MISSING, BrokenSource, Edition, FoundSource, VersionInfo
from obis.runtime.support import AssistantLine, SupportReport
from obis.runtime.system import Fix, SystemProbe, SystemReport, run_as_root
from obis.runtime.version import latest_saas

SETUP_EVENT = "setup-progress"
WEEK = 7 * 24 * 3600.0
FIRST_VERSION = "20.0"
"""Downloaded by itself on the first launch: the newest Odoo."""
GITHUB_WAIT_SECONDS = 15 * 60
GITHUB_TASK = "github"
TOOLS_TASK = "tools"

TaskState = Literal["running", "done", "failed", "noAccess"]
Emit = Callable[[str, Any], None]
Spawn = Callable[[Callable[[], None]], None]

log = logging.getLogger(__name__)


class Task(CamelModel):
    state: TaskState
    progress: int | None = None
    message: str


class TaskUpdate(CamelModel):
    key: str
    task: Task


class GithubStatus(CamelModel):
    installed: bool
    """Always true: signing in needs nothing installed. Kept for the UI."""
    connected: bool
    enterprise: bool
    unreachable: bool


class SetupStatus(CamelModel):
    system: SystemReport
    versions: list[str]
    sources: list[VersionInfo]
    broken: list[BrokenSource]
    found: list[FoundSource]
    ai_ready: bool
    tasks: dict[str, Task]


class OdooVersions(CamelModel):
    downloaded: list[VersionInfo]
    downloads_folder: str


class PublishedVersions(CamelModel):
    available: list[str]
    latest_saas: str | None


def running(progress: int | None, message: str) -> Task:
    return Task(state="running", progress=progress, message=message)


def finished(state: TaskState, message: str) -> Task:
    return Task(state=state, message=message)


class TaskRegistry:
    """The setup's long steps of this run of the app; one run per key at a time."""

    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()

    def start(self, key: str, task: Task) -> bool:
        with self._lock:
            current = self._tasks.get(key)
            if current is not None and current.state == "running":
                return False
            self._tasks[key] = task
            return True

    def update(self, key: str, task: Task) -> None:
        with self._lock:
            self._tasks[key] = task

    def snapshot(self) -> dict[str, Task]:
        with self._lock:
            return dict(self._tasks)


@dataclass
class Machine:
    """What the setup learns from or does to the computer, replaceable in tests."""

    system: Callable[[], SystemProbe]
    elevate: Callable[[str], str] = run_as_root
    home: Path = field(default_factory=Path.home)
    user: str = ""


def _in_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, daemon=True).start()


class Setup:
    def __init__(
        self,
        runtime: Runtime,
        emit: Emit,
        machine: Machine | None = None,
        spawn: Spawn = _in_thread,
        read_source: Callable[[str], None] = lambda _: None,
    ) -> None:
        """`read_source` prepares what the AI looks up in a version's source."""
        self.runtime = runtime
        self.tasks = TaskRegistry()
        self._emit = emit
        self._machine = machine or Machine(system=lambda: system.probe(runtime.engine))
        self._spawn = spawn
        self._read_source = read_source

    def status(self, ai_ready: bool) -> SetupStatus:
        sources = [v for v in self.runtime.downloaded_versions() if v.community != MISSING]
        return SetupStatus(
            system=system.report(self._machine.system()),
            versions=[v.version for v in sources],
            sources=sources,
            broken=self.runtime.broken_sources(),
            found=self.runtime.unused_sources(self._machine.home),
            ai_ready=ai_ready,
            tasks=self.tasks.snapshot(),
        )

    def use_found_sources(self) -> list[str]:
        return self.runtime.use_found_sources(self._machine.home)

    def github_status(self) -> GithubStatus:
        access = self.runtime.github_access()
        return GithubStatus(
            installed=True,
            connected=access.community,
            enterprise=access.enterprise,
            unreachable=access.unreachable,
        )

    def install_tools(self) -> None:
        """Start the Odoo engine and its database server; asks for the password only
        when the engine itself is stopped. Progress arrives as the "tools" task."""
        self._run_tools(
            "Starting the Odoo engine…",
            "Everything is ready.",
            lambda: system.plan(self._machine.system()),
        )

    def repair_postgres(self) -> None:
        """A new database server on the same data: the databases are kept."""
        self._run_tools(
            "Repairing the database server…",
            "The database server is repaired.",
            lambda: [Fix.START_DATABASE_SERVER],
            repair=True,
        )

    def prepare_odoo(self, version: str) -> None:
        """Download the version's Odoo engine now, in the background ("python:<version>")."""
        if self.runtime.source_state(version, Edition.COMMUNITY) == MISSING:
            raise OdooError(f"Odoo {version} is not on this computer.")
        key = f"python:{version}"
        if not self._start(key, running(0, "Downloading the Odoo engine… (a few minutes)")):
            return

        def work() -> None:
            def progress(percent: int) -> None:
                self._update(key, running(percent, "Downloading the Odoo engine… (a few minutes)"))

            try:
                self.runtime.ensure_image(version, progress)
            except (OdooError, OSError) as error:
                self._update(key, finished("failed", _last_line(error)))
                return
            self._update(key, finished("done", "Ready."))

        self._spawn(work)

    def download_odoo(self, version: str, edition: Edition) -> None:
        """Download a version's edition in the background; after Community, its Odoo
        engine too, so the first spec is fast."""
        key = f"{edition.value}:{version}"
        if not self._start(key, running(0, "Downloading…")):
            return

        def work() -> None:
            def progress(percent: int | None) -> None:
                message = (
                    "Downloading…" if percent is not None else "Preparing Odoo… (a few minutes)"
                )
                self._update(key, running(percent, message))

            try:
                self.runtime.download_and_prepare(version, edition, progress)
            except NoAccess as error:
                self._update(key, finished("noAccess", str(error)))
                return
            except (OdooError, OSError) as error:
                self._update(key, finished("failed", str(error)))
                return
            self._update(key, finished("done", "Ready."))
            self._read_ahead(version)

        self._spawn(work)

    def source_changed(self, version: str) -> None:
        self._spawn(lambda: self._read_ahead(version))

    def _read_ahead(self, version: str) -> None:
        """Without it the first question about the version would wait for the reading."""
        try:
            self._read_source(version)
        except Exception as error:
            log.warning("could not read the source of Odoo %s: %s", version, error)

    def github_connect(
        self, wait_seconds: float = GITHUB_WAIT_SECONDS, every_seconds: float = 4
    ) -> GithubKey:
        """Give the key the person adds on GitHub. The "github" task finishes once GitHub
        knows it; Enterprise then downloads."""
        key = self.runtime.github.key()
        message = "Paste the key on GitHub, then click Add SSH key."
        self.tasks.update(GITHUB_TASK, running(None, message))
        self._emit_task(GITHUB_TASK, running(None, message))

        def work() -> None:
            deadline = time.monotonic() + wait_seconds
            while not self.runtime.github_access().community:
                if time.monotonic() > deadline:
                    self._update(
                        GITHUB_TASK,
                        finished("failed", "GitHub does not know the key yet: connect again."),
                    )
                    return
                time.sleep(every_seconds)
            self._update(GITHUB_TASK, finished("done", "GitHub is connected."))
            self._download_missing_enterprise()

        self._spawn(work)
        return key

    def report(self, assistants: list[AssistantLine], app_version: str) -> str:
        failed = [(k, t.message) for k, t in self.tasks.snapshot().items() if t.state == "failed"]
        return SupportReport(
            app_version=app_version,
            system=system.report(self._machine.system()),
            versions=self.runtime.downloaded_versions(),
            broken=self.runtime.broken_sources(),
            assistants=assistants,
            failed_steps=failed,
            home=self._machine.home,
            user=self._machine.user,
        ).render()

    def odoo_versions(self) -> OdooVersions:
        return OdooVersions(
            downloaded=self.runtime.downloaded_versions(),
            downloads_folder=str(self.runtime.downloads_dir),
        )

    def odoo_published_versions(self) -> PublishedVersions:
        available = self.runtime.available_versions()
        return PublishedVersions(available=available, latest_saas=latest_saas(available))

    def start_upkeep(self) -> None:
        """At start: the newest Odoo downloads by itself when no version is here yet;
        databases older app versions left are recorded; week-old versions are updated."""
        if not self.runtime.ready_versions():
            self.download_odoo(FIRST_VERSION, Edition.COMMUNITY)
        self._spawn(self._upkeep)

    def _upkeep(self) -> None:
        try:
            self.runtime.adopt_unknown_databases()
        except (OdooError, OSError) as error:
            log.warning("could not record the existing databases: %s", error)
        for version, error in self.runtime.update_stale_versions(WEEK):
            log.warning("could not update Odoo %s: %s", version, error)
        for version in self.runtime.ready_versions():
            self._read_ahead(version)

    def _download_missing_enterprise(self) -> None:
        if not self.runtime.github_access().enterprise:
            return
        for version in self.runtime.ready_versions():
            if self.runtime.source_state(version, Edition.ENTERPRISE) == MISSING:
                self.download_odoo(version, Edition.ENTERPRISE)

    def _run_tools(
        self,
        running_message: str,
        done_message: str,
        choose: Callable[[], list[Fix]],
        repair: bool = False,
    ) -> None:
        if not self._start(TOOLS_TASK, running(None, running_message)):
            raise OdooError("The Odoo engine is already being set up.")
        try:
            for fix in choose():
                self._apply(fix, repair)
            self._verify()
        except (OdooError, OSError) as error:
            self._update(TOOLS_TASK, finished("failed", str(error)))
            raise
        self._update(TOOLS_TASK, finished("done", done_message))

    def _apply(self, fix: Fix, repair: bool) -> None:
        if fix is Fix.START_ENGINE:
            self._machine.elevate(system.START_ENGINE_SCRIPT)
        elif repair:
            self.runtime.engine.recreate_postgres()
        else:
            self.runtime.engine.ensure_postgres()

    def _verify(self) -> None:
        problem = next(
            (r for r in system.report(self._machine.system()).requirements if not r.ok), None
        )
        if problem is not None:
            raise OdooError(problem.problem)

    def _start(self, key: str, task: Task) -> bool:
        if not self.tasks.start(key, task):
            return False
        self._emit_task(key, task)
        return True

    def _update(self, key: str, task: Task) -> None:
        self.tasks.update(key, task)
        self._emit_task(key, task)

    def _emit_task(self, key: str, task: Task) -> None:
        self._emit(SETUP_EVENT, TaskUpdate(key=key, task=task))


def _last_line(error: Exception) -> str:
    """The last line says what failed."""
    lines = str(error).strip().splitlines()
    return lines[-1] if lines else str(error)
