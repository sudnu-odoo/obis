"""Local Odoo for screenshots and for people to try: sources, databases and servers,
all run in containers.

```text
<root>/sources/<version>/odoo   Odoo source (a link to the download or the person's folder)
<root>/downloads/<version>      downloaded sources, one worktree per edition
<root>/data                     Odoo's data dir (filestores)
<root>/state                    the database catalog and locks
<root>/ssh                      the key for GitHub (only readable by the person)
```

Databases are numbered per version (`specs_db_19_1`, shown as "db-19-1"); they never
hold customer data. Servers keep running between chat turns: the container engine
remembers them, so every process using this folder finds them again.
"""

from __future__ import annotations

import contextlib
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx

from odoo_ai.runtime.database_names import DB_PREFIX, DatabaseSpec
from odoo_ai.runtime.databases import Databases
from odoo_ai.runtime.docker_engine import DockerEngine, Engine, OdooJob
from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.github import GithubAccount
from odoo_ai.runtime.images import (
    RECIPE_DIR,
    published_image,
    runtime_image,
    series,
    ubuntu_release,
)
from odoo_ai.runtime.sources import ENTERPRISE_GIT_URL, ODOO_GIT_URL, Sources
from odoo_ai.runtime.state import file_lock, tail
from odoo_ai.runtime.version import validate_version

START_TIMEOUT = 600.0
"""Longest wait for a server to answer."""
EXIT_STOP_TIMEOUT = 5.0

COMMUNITY_MOUNT = "/odoo/community"
ENTERPRISE_MOUNT = "/odoo/enterprise"
ADDONS_MOUNT = "/odoo/addons"
DATA_MOUNT = "/odoo/data"


@dataclass(frozen=True)
class Running:
    """A running Odoo server."""

    database: str
    port: int

    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


class Runtime(Sources, Databases):
    def __init__(
        self,
        root: Path,
        *,
        engine: Engine | None = None,
        github: GithubAccount | None = None,
        downloads_dir: Path | None = None,
        odoo_git_url: str = ODOO_GIT_URL,
        enterprise_git_url: str = ENTERPRISE_GIT_URL,
        enterprise: dict[str, Path] | None = None,
        network_timeout: float = 20.0,
    ) -> None:
        self.root = Path(root)
        self.engine: Engine = engine or DockerEngine()
        self.github = github or GithubAccount(self.root / "ssh")
        self.downloads_dir = downloads_dir or self.root / "downloads"
        self.odoo_git_url = odoo_git_url
        self.enterprise_git_url = enterprise_git_url
        self.enterprise = dict(enterprise or {})
        """Enterprise source folder per version, instead of the downloaded one."""
        self.network_timeout = network_timeout
        self._sizes: dict[str, tuple[int, float]] = {}
        self._sizes_lock = threading.Lock()

    def data_dir(self) -> Path:
        return self.root / "data"

    def state_dir(self) -> Path:
        return self.root / "state"

    def github_token(self) -> str | None:
        """The GitHub sign-in that reads the app's private releases, or `None`."""
        try:
            return (self.root / "github-token").read_text().strip() or None
        except FileNotFoundError:
            return None

    def python_ready(self, version: str) -> bool:
        """The version's Odoo engine (Python and Odoo's libraries) is on this computer."""
        try:
            return self.engine.has_image(runtime_image(version))
        except (OdooError, OSError):
            return False

    def ensure_image(
        self, version: str, on_progress: Callable[[int], None] = lambda _: None
    ) -> None:
        image = runtime_image(version)
        if self.engine.has_image(image):
            return
        published = published_image(version)
        if published is not None:
            try:
                self.engine.pull_image(published, on_progress)
            except OdooError:
                pass
            else:
                self.engine.tag_image(published, image)
                return
        self._build_image(version, on_progress)

    def _build_image(self, version: str, on_progress: Callable[[int], None]) -> None:
        """From the recipe shipped with the app and the series' requirements, read from
        the downloaded source so it matches the code that will run."""
        requirements = self.ensure_source(version) / "requirements.txt"
        if not requirements.is_file():
            raise OdooError(f"The Odoo {version} source has no requirements.txt.")
        with tempfile.TemporaryDirectory() as context:
            shutil.copy(RECIPE_DIR / "Dockerfile", context)
            shutil.copy(requirements, context)
            self.engine.build_image(
                runtime_image(version),
                Path(context),
                {"VERSION": series(version), "UBUNTU": ubuntu_release(version)},
                on_progress,
            )

    def prepare_version(self, version: str) -> None:
        """The source and the engine of the version, downloaded when missing."""
        self.ensure_source(version)
        self.ensure_image(version)

    def databases(self) -> list[str]:
        """The runtime's own databases (`specs_*`)."""
        return [
            n
            for n in self.psql("postgres", "SELECT datname FROM pg_database")
            if n.startswith(DB_PREFIX)
        ]

    def ensure_database(self, version: str, modules: list[str], demo_data: bool) -> str:
        """The database with these modules, made unless it exists. Returns its name."""
        validate_version(version)
        # Several assistants can ask at once: one at a time per version prepares the
        # source and the database, so none sees a database still being built.
        with self.setup_lock(version):
            spec = DatabaseSpec(version, modules, demo_data, self.enterprise_available(version))
            name = spec.name()
            if name not in self.databases():
                self.install(name, spec)
            self.remember_auto(name, spec)
        return name

    def delete_database(self, name: str) -> None:
        with self.setup_lock(self.database_version(name)):
            self.drop_database(name)
            self.forget(name)

    def ensure_running(self, version: str, database: str) -> Running:
        """Start the database's server (or reuse the running one) and wait until it answers."""
        validate_version(version)
        if running := self.already_running(database):
            return running
        with self.setup_lock(version):
            container = self.engine.odoo_container(database)
            if container and container.running and container.port:
                port = container.port
            else:
                self.prepare_version(version)
                job = self.odoo_job(version, database, self.runs_enterprise(database), [])
                port = self.engine.start_odoo(job)
        return self._wait_until_answering(database, port)

    def already_running(self, database: str) -> Running | None:
        try:
            container = self.engine.odoo_container(database)
        except (OdooError, OSError):
            return None
        if container and container.running and container.port and answers(container.port):
            return Running(database, container.port)
        return None

    def is_running(self, database: str) -> bool:
        return self.already_running(database) is not None

    def version_running(self, version: str) -> bool:
        """Whether an Odoo of this version runs now: its sources must not change under it."""
        try:
            running = self.engine.odoo_databases()
        except (OdooError, OSError):
            return False
        return any(self.database_version(db) == version for db in running)

    def stop_all(self) -> None:
        """Stop every Odoo server; at exit, an engine that is gone has nothing running."""
        try:
            for database in self.engine.odoo_databases():
                self.engine.remove_odoo(database, EXIT_STOP_TIMEOUT)
        except (OdooError, OSError):
            pass

    def odoo_job(self, version: str, database: str, enterprise: bool, args: list[str]) -> OdooJob:
        """odoo-bin in a container: the client's modules first, so theirs win over a
        same-named one, then Enterprise when asked and here, then Community."""
        mounts = {self.source_dir(version).resolve(): COMMUNITY_MOUNT}
        addons = []
        extra = self.load_catalog().get(database)
        for index, folder in enumerate(extra.extra_addons if extra else []):
            mounts[Path(folder).resolve()] = f"{ADDONS_MOUNT}/{index}"
            addons.append(f"{ADDONS_MOUNT}/{index}")
        if enterprise and (ee := self.enterprise_dir(version)):
            mounts[ee.resolve()] = ENTERPRISE_MOUNT
            addons.append(ENTERPRISE_MOUNT)
        addons.append(f"{COMMUNITY_MOUNT}/addons")
        command = [
            f"{COMMUNITY_MOUNT}/odoo-bin",
            "-d",
            database,
            "--addons-path",
            ",".join(addons),
            "--data-dir",
            DATA_MOUNT,
            "--log-level=warn",
            *args,
        ]
        return OdooJob(
            database=database,
            image=runtime_image(version),
            command=command,
            mounts=mounts,
            writable={self.data_dir(): DATA_MOUNT},
        )

    @contextlib.contextmanager
    def setup_lock(self, version: str) -> Iterator[None]:
        """One at a time per version, across every process using this folder."""
        with file_lock(self.state_dir() / f"setup-{version}.lock"):
            yield

    def psql(self, database: str, sql: str) -> list[str]:
        """One SQL statement's result rows, trimmed, without empty ones."""
        out = self.engine.psql(database, sql)
        return [line.strip() for line in out.splitlines() if line.strip()]

    def _wait_until_answering(self, database: str, port: int) -> Running:
        started = time.monotonic()
        while not answers(port):
            container = self.engine.odoo_container(database)
            if container is None or not container.running:
                self._abandon(database, "Odoo stopped while starting")
            if time.monotonic() - started > START_TIMEOUT:
                self._abandon(database, f"Odoo did not start within {START_TIMEOUT:.0f} s")
            time.sleep(0.25)
        return Running(database, port)

    def _abandon(self, database: str, why: str) -> None:
        log = tail(self.engine.odoo_logs(database))
        self.engine.remove_odoo(database, 0)
        raise OdooError(f"{why}:\n{log}")


def answers(port: int) -> bool:
    """Whether Odoo answers HTTP: the engine accepts connections on the port before
    Odoo inside listens, so an open port alone says nothing."""
    try:
        httpx.get(f"http://127.0.0.1:{port}/web/health", timeout=1.0)
    except httpx.HTTPError:
        return False
    return True
