"""A container engine without containers: databases are dictionaries, servers are tiny
HTTP servers on free ports, and every Odoo run is recorded."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from obis.runtime.docker_engine import EngineState, OdooContainer, OdooJob
from obis.runtime.errors import OdooError


class _Answer(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


@dataclass
class FakeDatabase:
    modules: set[str] = field(default_factory=set)
    version: str = ""
    odoo: bool = True


@dataclass
class FakeEngine:
    state_now: EngineState = EngineState.READY
    images: set[str] = field(default_factory=set)
    pulled: list[str] = field(default_factory=list)
    built: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    unpublished: bool = False
    dbs: dict[str, FakeDatabase] = field(default_factory=dict)
    jobs: list[OdooJob] = field(default_factory=list)
    failing_modules: set[str] = field(default_factory=set)
    dies_on_start: bool = False
    postgres: bool = False
    postgres_starts: int = 0
    servers: dict[str, tuple[ThreadingHTTPServer | None, int]] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def state(self) -> EngineState:
        return self.state_now

    def has_image(self, image: str) -> bool:
        self._reachable()
        return image in self.images

    def pull_image(self, image: str, on_progress: Callable[[int], None]) -> None:
        self._reachable()
        if self.unpublished:
            raise OdooError(f"Could not download {image}: not found")
        for percent in (0, 50, 100):
            on_progress(percent)
        self.pulled.append(image)
        self.images.add(image)

    def tag_image(self, image: str, name: str) -> None:
        assert image in self.images
        self.images.add(name)

    def build_image(
        self, name: str, context: Path, args: dict[str, str], on_progress: Callable[[int], None]
    ) -> None:
        self._reachable()
        assert {p.name for p in context.iterdir()} == {"Dockerfile", "requirements.txt"}
        on_progress(100)
        self.built.append((name, args))
        self.images.add(name)

    def ensure_postgres(self) -> None:
        self._reachable()
        if not self.postgres:
            self.postgres_starts += 1
        self.postgres = True

    def postgres_running(self) -> bool:
        return self.postgres

    def recreate_postgres(self) -> None:
        self.postgres = False
        self.ensure_postgres()

    def psql(self, database: str, sql: str) -> str:
        self.ensure_postgres()
        with self.lock:
            return self._sql(database, sql)

    def run_odoo(self, job: OdooJob) -> tuple[bool, str]:
        self.ensure_postgres()
        self.jobs.append(job)
        db = _arg(job.command, "-d")
        modules = (_arg(job.command, "-i") or _arg(job.command, "-u") or "").split(",")
        with self.lock:
            target = self.dbs.setdefault(db, FakeDatabase(version=_version(job.image)))
            if self.failing_modules & set(modules):
                return False, f"odoo: cannot install {','.join(modules)}"
            target.modules |= {"base", *modules} - {""}
        return True, ""

    def start_odoo(self, job: OdooJob) -> int:
        self.jobs.append(job)
        db = _arg(job.command, "-d")
        if self.dies_on_start:
            self.servers[db] = (None, 1)
            return 1
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Answer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers[db] = (server, server.server_address[1])
        return server.server_address[1]

    def odoo_container(self, database: str) -> OdooContainer | None:
        self._reachable()
        found = self.servers.get(database)
        return OdooContainer(found[0] is not None, found[1]) if found else None

    def odoo_logs(self, database: str) -> str:
        return f"log of {database}"

    def remove_odoo(self, database: str, timeout: float) -> None:
        self._reachable()
        server, _ = self.servers.pop(database, (None, 0))
        if server:
            server.shutdown()
            server.server_close()

    def odoo_databases(self) -> list[str]:
        self._reachable()
        return [db for db, (server, _) in self.servers.items() if server]

    def _reachable(self) -> None:
        if self.state_now is not EngineState.READY:
            raise OdooError("The Odoo engine isn't running.")

    def _sql(self, database: str, sql: str) -> str:  # noqa: PLR0911
        if database != "postgres" and database not in self.dbs:
            raise OdooError(f'database "{database}" does not exist')
        if sql == "SELECT datname FROM pg_database":
            return "\n".join(["postgres", *self.dbs])
        if sql.startswith("SELECT datname, pg_database_size"):
            return "\n".join(f"{n}|{1000 + len(n)}" for n in self.dbs)
        if match := re.fullmatch(r'CREATE DATABASE "(\w+)" TEMPLATE "(\w+)"', sql):
            source = self.dbs.get(match[2])
            if source is None:
                raise OdooError(f'template database "{match[2]}" does not exist')
            self.dbs[match[1]] = FakeDatabase(set(source.modules), source.version, source.odoo)
            return ""
        if match := re.fullmatch(r'DROP DATABASE IF EXISTS "(\w+)"', sql):
            self.dbs.pop(match[1], None)
            return ""
        db = self.dbs[database]
        if not db.odoo:
            raise OdooError('relation "ir_module_module" does not exist')
        if "latest_version" in sql:
            return f"{db.version}.1.3"
        if "application" in sql:
            return "\n".join(sorted(db.modules - {"base"}))
        if "state = 'installed'" in sql:
            return "\n".join(sorted(db.modules))
        raise AssertionError(f"unexpected SQL: {sql}")


def _arg(command: list[str], flag: str) -> str | None:
    return command[command.index(flag) + 1] if flag in command else None


def _version(image: str) -> str:
    return image.rpartition(":")[2]
