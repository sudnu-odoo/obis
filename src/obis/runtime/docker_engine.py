"""The only module that talks to Docker.

One PostgreSQL container holds every database (data in a named volume, published
only on 127.0.0.1). Each running Odoo database gets its own container from the
runtime image of its version; one-off runs (install, update) get a short-lived one.
The Odoo source and the client's modules are mounted read-only; the filestore is a
folder of the runtime, written as the person's own user.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import docker
import docker.errors

from obis.runtime.errors import EngineUnavailable, OdooError
from obis.runtime.images import POSTGRES_IMAGE

PREFIX = "obis"
NETWORK = PREFIX
POSTGRES_CONTAINER = f"{PREFIX}-postgres"
POSTGRES_VOLUME = f"{PREFIX}-postgres"
DB_USER = "odoo"
# The server is reachable only from this computer and holds no customer data.
DB_PASSWORD = "odoo"
DATABASE_LABEL = f"{PREFIX}.database"
ODOO_PORT = 8069
POSTGRES_READY_TIMEOUT = 60.0

NOT_RUNNING = "The Odoo engine isn't running."


class EngineState(StrEnum):
    READY = "ready"
    MISSING = "missing"
    STOPPED = "stopped"
    NO_ACCESS = "noAccess"


@dataclass(frozen=True)
class OdooJob:
    """One Odoo process to run in a container: `command` uses the paths in `mounts`."""

    database: str
    image: str
    command: list[str]
    mounts: dict[Path, str] = field(default_factory=dict)
    """Host folder -> where the container sees it, read-only."""
    writable: dict[Path, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OdooContainer:
    running: bool
    port: int | None


class Engine(Protocol):
    def state(self) -> EngineState: ...
    def has_image(self, image: str) -> bool: ...
    def pull_image(self, image: str, on_progress: Callable[[int], None]) -> None: ...
    def tag_image(self, image: str, name: str) -> None: ...
    def build_image(
        self, name: str, context: Path, args: dict[str, str], on_progress: Callable[[int], None]
    ) -> None: ...
    def ensure_postgres(self) -> None: ...
    def postgres_running(self) -> bool: ...
    def recreate_postgres(self) -> None: ...
    def psql(self, database: str, sql: str) -> str: ...
    def run_odoo(self, job: OdooJob) -> tuple[bool, str]: ...
    def start_odoo(self, job: OdooJob) -> int: ...
    def odoo_container(self, database: str) -> OdooContainer | None: ...
    def odoo_logs(self, database: str) -> str: ...
    def remove_odoo(self, database: str, timeout: float) -> None: ...
    def odoo_databases(self) -> list[str]: ...


def container_name(database: str) -> str:
    return f"{PREFIX}-{database}"


def engine_problem(state: EngineState) -> str:
    return {
        EngineState.READY: "",
        EngineState.MISSING: "The Odoo engine is not installed.",
        EngineState.STOPPED: NOT_RUNNING,
        EngineState.NO_ACCESS: "The app is not allowed to use the Odoo engine yet.",
    }[state]


class DockerEngine:
    """The engine on this computer, reached through the Docker socket."""

    def __init__(self) -> None:
        self._client: Any = None

    def state(self) -> EngineState:
        try:
            self._docker().ping()
        except Exception:
            return self._why_unreachable()
        return EngineState.READY

    def has_image(self, image: str) -> bool:

        try:
            self._docker().images.get(image)
        except docker.errors.ImageNotFound:
            return False
        return True

    def pull_image(self, image: str, on_progress: Callable[[int], None]) -> None:

        repository, _, tag = image.rpartition(":")
        layers: dict[str, tuple[int, int]] = {}
        try:
            for event in self._docker().api.pull(repository, tag=tag, stream=True, decode=True):
                if "error" in event:
                    raise OdooError(f"Could not download the Odoo engine: {event['error']}")
                _count_layer(layers, event)
                on_progress(_pull_percent(layers))
        except docker.errors.APIError as error:
            raise OdooError(f"Could not download {image}: {error.explanation}") from error
        on_progress(100)

    def tag_image(self, image: str, name: str) -> None:
        repository, _, tag = name.rpartition(":")
        self._docker().images.get(image).tag(repository, tag)

    def build_image(
        self, name: str, context: Path, args: dict[str, str], on_progress: Callable[[int], None]
    ) -> None:
        """Takes several minutes. Progress creeps up with Docker's output, as the build
        is one long step whose length is not known in advance."""
        percent = 0
        output: list[str] = []
        try:
            for event in self._docker().api.build(
                path=str(context), tag=name, buildargs=args, rm=True, decode=True
            ):
                if "error" in event:
                    log = "".join(output[-30:])
                    raise OdooError(f"Could not prepare the Odoo engine:\n{log}{event['error']}")
                output.append(event.get("stream", ""))
                percent = min(95, percent + 1) if len(output) % 20 == 0 else percent
                on_progress(percent)
        except docker.errors.APIError as error:
            raise OdooError(f"Could not prepare the Odoo engine: {error.explanation}") from error
        on_progress(100)

    def ensure_postgres(self) -> None:

        client = self._docker()
        self._ensure_network()
        try:
            container = client.containers.get(POSTGRES_CONTAINER)
        except docker.errors.NotFound:
            if not self.has_image(POSTGRES_IMAGE):
                self.pull_image(POSTGRES_IMAGE, lambda _: None)
            container = client.containers.run(
                POSTGRES_IMAGE,
                name=POSTGRES_CONTAINER,
                detach=True,
                network=NETWORK,
                environment={"POSTGRES_USER": DB_USER, "POSTGRES_PASSWORD": DB_PASSWORD},
                volumes={POSTGRES_VOLUME: {"bind": "/var/lib/postgresql/data", "mode": "rw"}},
                ports={"5432/tcp": ("127.0.0.1", None)},
            )
        if container.status != "running":
            container.start()
        self._wait_for_postgres(container)

    def postgres_running(self) -> bool:

        try:
            return self._docker().containers.get(POSTGRES_CONTAINER).status == "running"
        except (docker.errors.NotFound, EngineUnavailable):
            return False

    def recreate_postgres(self) -> None:
        """A new server container on the same volume: the databases are kept."""

        with contextlib.suppress(docker.errors.NotFound):
            self._docker().containers.get(POSTGRES_CONTAINER).remove(force=True)
        self.ensure_postgres()

    def psql(self, database: str, sql: str) -> str:
        self.ensure_postgres()
        container = self._docker().containers.get(POSTGRES_CONTAINER)
        code, (out, err) = container.exec_run(
            ["psql", "-U", DB_USER, "-d", database, "-At", "-c", sql], demux=True
        )
        stdout, stderr = (out or b"").decode(), (err or b"").decode()
        if code != 0:
            raise OdooError(f"The database server refused:\n{(stdout + stderr).strip()[-1500:]}")
        return stdout

    def run_odoo(self, job: OdooJob) -> tuple[bool, str]:
        self.ensure_postgres()
        container = self._docker().containers.run(
            job.image, self._odoo_command(job), detach=True, **self._odoo_options(job)
        )
        try:
            code = container.wait().get("StatusCode", 1)
            return code == 0, container.logs().decode(errors="replace")
        finally:
            container.remove(force=True)

    def start_odoo(self, job: OdooJob) -> int:
        self.ensure_postgres()
        self._remove_quietly(container_name(job.database))
        container = self._docker().containers.run(
            job.image,
            self._odoo_command(job),
            detach=True,
            name=container_name(job.database),
            ports={f"{ODOO_PORT}/tcp": ("127.0.0.1", None)},
            labels={DATABASE_LABEL: job.database},
            **self._odoo_options(job),
        )
        container.reload()
        port = _published_port(container)
        if port is None:
            raise OdooError(f"Odoo for {job.database} got no address.")
        return port

    def odoo_container(self, database: str) -> OdooContainer | None:

        try:
            container = self._docker().containers.get(container_name(database))
        except docker.errors.NotFound:
            return None
        return OdooContainer(container.status == "running", _published_port(container))

    def odoo_logs(self, database: str) -> str:

        try:
            container = self._docker().containers.get(container_name(database))
        except docker.errors.NotFound:
            return ""
        return container.logs(tail=200).decode(errors="replace")

    def remove_odoo(self, database: str, timeout: float) -> None:

        try:
            container = self._docker().containers.get(container_name(database))
        except docker.errors.NotFound:
            return
        container.stop(timeout=int(timeout))
        container.remove(force=True)

    def odoo_databases(self) -> list[str]:
        containers = self._docker().containers.list(filters={"label": DATABASE_LABEL})
        return [c.labels[DATABASE_LABEL] for c in containers]

    def _odoo_command(self, job: OdooJob) -> list[str]:
        return [
            "python3",
            *job.command,
            f"--db_host={POSTGRES_CONTAINER}",
            "--db_port=5432",
            f"--db_user={DB_USER}",
            f"--db_password={DB_PASSWORD}",
            f"--http-port={ODOO_PORT}",
            # Odoo 20.0 answers only inside the container by default; the port is
            # published on this computer's own address only.
            "--http-interface=0.0.0.0",
        ]

    def _odoo_options(self, job: OdooJob) -> dict[str, Any]:
        volumes = {str(host): {"bind": inside, "mode": "ro"} for host, inside in job.mounts.items()}
        for host, inside in job.writable.items():
            host.mkdir(parents=True, exist_ok=True)
            volumes[str(host)] = {"bind": inside, "mode": "rw"}
        return {
            "network": NETWORK,
            "volumes": volumes,
            "user": f"{os.getuid()}:{os.getgid()}",
            # The person's uid has no account in the image: Odoo up to 18.0 asks
            # getpass.getuser() at start, which then needs USER to answer.
            "environment": {"HOME": "/tmp", "USER": "odoo", "LOGNAME": "odoo"},
        }

    def _ensure_network(self) -> None:
        client = self._docker()
        if not client.networks.list(names=[NETWORK]):
            client.networks.create(NETWORK)

    def _wait_for_postgres(self, container: Any) -> None:
        deadline = time.monotonic() + POSTGRES_READY_TIMEOUT
        while container.exec_run(["pg_isready", "-U", DB_USER, "-q"]).exit_code != 0:
            if time.monotonic() > deadline:
                raise OdooError("The database server did not start.")
            time.sleep(0.5)

    def _remove_quietly(self, name: str) -> None:

        with contextlib.suppress(docker.errors.NotFound):
            self._docker().containers.get(name).remove(force=True)

    def _docker(self) -> Any:
        if self._client is None:
            try:
                self._client = docker.from_env(timeout=120)
            except docker.errors.DockerException as error:
                raise EngineUnavailable(engine_problem(self._why_unreachable())) from error
        return self._client

    def _why_unreachable(self) -> EngineState:
        socket = Path("/var/run/docker.sock")
        if socket.exists() and not os.access(socket, os.R_OK | os.W_OK):
            return EngineState.NO_ACCESS
        if shutil.which("docker") or shutil.which("dockerd"):
            return EngineState.STOPPED
        return EngineState.MISSING


def _count_layer(layers: dict[str, tuple[int, int]], event: dict[str, Any]) -> None:
    detail = event.get("progressDetail") or {}
    layer = event.get("id")
    if layer and detail.get("total"):
        layers[layer] = (detail.get("current", 0), detail["total"])
    elif layer and event.get("status") in {"Download complete", "Pull complete"}:
        done = layers.get(layer, (1, 1))[1]
        layers[layer] = (done, done)


def _pull_percent(layers: dict[str, tuple[int, int]]) -> int:
    total = sum(t for _, t in layers.values())
    return min(99, sum(c for c, _ in layers.values()) * 100 // total) if total else 0


def _published_port(container: Any) -> int | None:
    bindings = (container.attrs.get("NetworkSettings", {}).get("Ports") or {}).get(
        f"{ODOO_PORT}/tcp"
    )
    return int(bindings[0]["HostPort"]) if bindings else None
