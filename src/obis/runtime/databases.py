"""Databases the person manages from the app: a catalog with each database's friendly
name and details, and the actions on them: create, rename, duplicate, reset, stop,
delete and installing missing apps.

A database is only ever made fresh or copied from another local one: there is no way
in to restore a client's backup, so customer data never reaches the assistant.
"""

from __future__ import annotations

import contextlib
import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import Field

from obis.runtime.database_names import (
    DB_PREFIX,
    DatabaseSpec,
    DbName,
    clean_modules,
    demo_flags,
    number_prefix,
)
from obis.runtime.errors import OdooError
from obis.runtime.models import CamelModel
from obis.runtime.ready_copies import ReadyCopies
from obis.runtime.state import edit_json, now_ms, read_json, tail, write_json
from obis.runtime.version import OdooVersion, validate_version

if TYPE_CHECKING:
    from obis.runtime.runtime import Runtime

CATALOG = "databases.json"
SESSION_FILE = "odoo.json"
"""In a session folder: the database the session's screenshots use."""
STOP_TIMEOUT = 10.0


class DatabaseInfo(CamelModel):
    name: str
    """PostgreSQL name, always `specs_*`."""
    label: str
    version: str
    modules: list[str]
    demo_data: bool
    enterprise: bool
    auto: bool
    """Made by the assistant for screenshots rather than by a person."""
    extra_addons: list[str] = Field(default_factory=list)
    protected: bool = False
    """The person wants it kept as it is: nothing is installed, made or changed in it."""
    created_at: int
    last_used: int
    size_bytes: int = 0
    running: bool = False

    @classmethod
    def fresh(cls, name: str, label: str, spec: DatabaseSpec, auto: bool) -> DatabaseInfo:
        return cls(
            name=name,
            label=label,
            version=spec.version,
            modules=spec.modules,
            demo_data=spec.demo_data,
            enterprise=spec.enterprise,
            auto=auto,
            created_at=now_ms(),
            last_used=now_ms(),
        )

    def spec(self) -> DatabaseSpec:
        return DatabaseSpec(self.version, self.modules, self.demo_data, self.enterprise)

    def stored(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True, exclude={"size_bytes", "running"})


class NewDatabase(CamelModel):
    """What the "New database" form asks for."""

    label: str
    version: str
    modules: list[str]
    demo_data: bool
    enterprise: bool = False


def session_database(session_dir: Path) -> str | None:
    """The database a session's screenshots use; `None` means Auto."""
    try:
        value = json.loads((session_dir / SESSION_FILE).read_text())
    except (OSError, ValueError):
        return None
    database = value.get("database") if isinstance(value, dict) else None
    return database if isinstance(database, str) else None


def set_session_database(session_dir: Path, database: str | None) -> None:
    path = session_dir / SESSION_FILE
    if database is None:
        path.unlink(missing_ok=True)
    else:
        write_json(path, {"database": database})


class Databases:
    """The database part of `Runtime`."""

    def list_databases(self: Runtime) -> list[DatabaseInfo]:
        """Every `specs_*` database, the person's own first, then the most recently used."""
        catalog = self.load_catalog()
        listed = []
        for name, size in self._database_sizes():
            info = catalog.get(name) or self._unknown(name)
            info = info.model_copy(update={"size_bytes": size, "running": self.is_running(name)})
            listed.append(info)
        return sorted(listed, key=lambda d: (d.auto, -d.last_used))

    def adopt_unknown_databases(self: Runtime) -> None:
        """Record the databases older app versions left behind. Run once at start."""
        catalog = self.load_catalog()
        found = [
            info
            for name in self.databases()
            if name not in catalog and (info := self._discover(name)) is not None
        ]

        def adopt(stored: dict[str, Any]) -> None:
            for info in found:
                stored.setdefault(info.name, info.stored())
            for name, entry in stored.items():
                if entry.get("auto") and not name.startswith(f"{DB_PREFIX}db_"):
                    entry["demoData"] = bool(DbName.parse(name).demo_data)

        self._edit_catalog(adopt)

    def database_info(self: Runtime, name: str) -> DatabaseInfo:
        if name not in self.databases():
            raise OdooError(f"The database {name} does not exist any more.")
        return self.load_catalog().get(name) or self._unknown(name)

    def create_database(self: Runtime, new: NewDatabase) -> DatabaseInfo:
        validate_version(new.version)
        label = new.label.strip()
        if not label:
            raise OdooError("Give the database a name.")
        if new.enterprise and not self.enterprise_available(new.version):
            raise OdooError(f"Enterprise is not available for Odoo {new.version} on this computer.")
        with self.setup_lock(new.version):
            name = self._numbered_name(new.version)
            spec = DatabaseSpec(new.version, new.modules, new.demo_data, new.enterprise)
            self.make_fresh(name, spec)
            info = DatabaseInfo.fresh(name, label, spec, auto=False)
            self._save_info(info)
        return info

    def rename_database(self: Runtime, name: str, label: str) -> None:
        label = label.strip()
        if not label:
            raise OdooError("Give the database a name.")
        self._save_info(self.database_info(name).model_copy(update={"label": label}))

    def is_protected(self: Runtime, name: str) -> bool:
        info = self.load_catalog().get(name)
        return info is not None and info.protected

    def protect_database(self: Runtime, name: str, protected: bool) -> None:
        self._save_info(self.database_info(name).model_copy(update={"protected": protected}))

    def duplicate_database(self: Runtime, name: str, label: str) -> DatabaseInfo:
        """A copy of the database and its files under a new name."""
        label = label.strip()
        if not label:
            raise OdooError("Give the copy a name.")
        source = self.database_info(name)
        with self.setup_lock(source.version):
            # PostgreSQL copies only a database nobody is connected to.
            self.stop_database(name)
            copy = self._numbered_name(source.version)
            try:
                self.copy_database(name, copy)
            except OdooError as error:
                raise OdooError(f"Could not copy the database: {error}") from error
            info = source.model_copy(
                update={
                    "name": copy,
                    "label": label,
                    "auto": False,
                    "protected": False,
                    "created_at": now_ms(),
                    "last_used": now_ms(),
                }
            )
            try:
                self._save_info(info)
            except (OSError, OdooError):
                self._drop_quietly(copy)
                raise
        return info

    def reset_database(self: Runtime, name: str) -> None:
        """Back to a fresh database with the same name and apps."""
        info = self.database_info(name)
        _refuse_protected(info)
        with self.setup_lock(info.version):
            self.drop_database(name)
            self.make_fresh(name, info.spec())
            self._save_info(info.model_copy(update={"created_at": now_ms()}))

    def stop_database(self: Runtime, name: str) -> None:
        self.engine.remove_odoo(name, STOP_TIMEOUT)

    def set_extra_addons(self: Runtime, name: str, folders: list[Path]) -> None:
        """The client's module folders the database runs with; a running server restarts."""
        info = self.database_info(name)
        extra = [str(f) for f in folders]
        if info.extra_addons == extra:
            return
        self.stop_database(name)
        self._save_info(info.model_copy(update={"extra_addons": extra}))

    def install_missing(self: Runtime, name: str, modules: list[str]) -> None:
        info = self.database_info(name)
        installed = self.installed_modules(name)
        missing = [m for m in clean_modules(modules) if m not in installed]
        if not missing:
            return
        _refuse_protected(info)
        try:
            self._run_modules(info, "-i", missing)
        except OdooError as error:
            raise OdooError(
                f"Could not install {', '.join(missing)} in {info.label}: {error}"
            ) from error
        self._save_info(info.model_copy(update={"modules": clean_modules(info.modules + missing)}))

    def update_modules(self: Runtime, name: str, modules: list[str]) -> None:
        modules = clean_modules(modules)
        if not modules:
            return
        info = self.database_info(name)
        _refuse_protected(info)
        try:
            self._run_modules(info, "-u", modules)
        except OdooError as error:
            raise OdooError(
                f"Could not update {', '.join(modules)} in {info.label}: {error}"
            ) from error

    def database_for_version(
        self: Runtime, version: str, modules: list[str], demo_data: bool
    ) -> str:
        """The most recently used database of the version, with the apps it lacks; or a
        new numbered one when the version has none."""
        validate_version(version)
        candidates = sorted(
            (d for d in self.list_databases() if d.version == version and d.demo_data == demo_data),
            key=lambda d: (d.last_used, d.created_at, d.name),
            reverse=True,
        )
        for candidate in candidates:
            if self._holds_odoo(candidate.name):
                self.install_missing(candidate.name, modules)
                return candidate.name
        made = self.create_database(
            NewDatabase(
                label=self.suggested_label(version),
                version=version,
                modules=modules,
                demo_data=demo_data,
                enterprise=self.enterprise_available(version),
            )
        )
        return made.name

    def open_database(self: Runtime, name: str) -> str:
        """Start the database's Odoo, note it was used, and give its login page."""
        info = self.database_info(name)
        self.touch_database(name)
        return f"{self.ensure_running(info.version, name).url()}/web/login"

    def touch_database(self: Runtime, name: str) -> None:
        fallback = self._unknown(name).stored()

        def touch(stored: dict[str, Any]) -> None:
            stored.setdefault(name, fallback)["lastUsed"] = now_ms()

        self._edit_catalog(touch)

    def installed_modules(self: Runtime, name: str) -> list[str]:
        return self.psql(name, "SELECT name FROM ir_module_module WHERE state = 'installed'")

    def standard_modules(self: Runtime, version: str, enterprise: bool) -> list[str]:
        """The modules Odoo ships for a version (with Enterprise's when asked and here)."""
        source = self.source_dir(version)
        folders = [source / "addons", source / "odoo" / "addons"]
        if enterprise and (ee := self.enterprise_dir(version)):
            folders.append(ee)
        return sorted(
            {
                child.name
                for folder in folders
                if folder.is_dir()
                for child in folder.iterdir()
                if (child / "__manifest__.py").is_file()
            }
        )

    def suggested_label(self: Runtime, version: str) -> str:
        """ "db-19-1", "db-19-2"…"""
        validate_version(version)
        return f"db-{version.removesuffix('.0')}-{self._next_number(version)}"

    def runs_enterprise(self: Runtime, database: str) -> bool:
        info = self.load_catalog().get(database)
        if info is not None:
            return info.enterprise
        return bool(DbName.parse(database).enterprise)

    def database_version(self: Runtime, name: str) -> str:
        info = self.load_catalog().get(name)
        return info.version if info else DbName.parse(name).version

    def remember_auto(self: Runtime, name: str, spec: DatabaseSpec) -> None:
        label = f"Auto {spec.version}"
        if spec.modules:
            label += f": {', '.join(spec.modules)}"
        entry = DatabaseInfo.fresh(name, label, spec, auto=True).stored()
        self._edit_catalog(lambda stored: stored.setdefault(name, entry))

    def forget(self: Runtime, name: str) -> None:
        self._edit_catalog(lambda stored: stored.pop(name, None))

    def install(self: Runtime, name: str, spec: DatabaseSpec) -> None:
        """Make the database with odoo-bin; a half-made one is removed on failure."""
        modules = ",".join(spec.modules) or "base"
        try:
            self._run_odoo_once(
                spec.version,
                name,
                spec.enterprise,
                ["-i", modules, *demo_flags(spec.version, spec.demo_data)],
            )
        except OdooError as error:
            # odoo-bin creates the database before installing: never leave a half-made one.
            self._drop_quietly(name)
            raise OdooError(
                f"Could not create the Odoo {spec.version} database with {modules}: {error}"
            ) from error

    def make_fresh(self: Runtime, name: str, spec: DatabaseSpec) -> None:
        """A fresh database with the apps of `spec`, from the closest ready copy; what had
        to be installed is kept as a copy for the next one."""
        copies = ReadyCopies(self)
        held = copies.start(name, spec)
        if held is None:
            empty = replace(spec, modules=[])
            self.install(name, empty)
            copies.keep(name, empty)
            held = []
        missing = [m for m in spec.modules if m not in held]
        if missing:
            self.install(name, replace(spec, modules=missing))
            copies.keep(name, spec)

    def copy_database(self: Runtime, source: str, copy: str) -> None:
        """A copy of a database nobody is connected to, and of its files; a half-made one
        is removed on failure."""
        self.psql("postgres", f'CREATE DATABASE "{copy}" TEMPLATE "{source}"')
        try:
            self._copy_files(source, copy)
        except OSError:
            with contextlib.suppress(OdooError):
                self.remove_database_files(copy)
            raise

    def drop_database(self: Runtime, name: str) -> None:
        if not name.startswith(DB_PREFIX):
            raise OdooError("Only databases made by this app can be deleted.")
        self.stop_database(name)
        self.remove_database_files(name)

    def remove_database_files(self: Runtime, name: str) -> None:
        self.psql("postgres", f'DROP DATABASE IF EXISTS "{name}"')
        shutil.rmtree(self.filestore(name), ignore_errors=True)

    def filestore(self: Runtime, name: str) -> Path:
        return self.data_dir() / "filestore" / name

    def load_catalog(self: Runtime) -> dict[str, DatabaseInfo]:
        try:
            stored = read_json(self._catalog_path()) or {}
        except OdooError:
            return {}
        return {name: DatabaseInfo.model_validate(entry) for name, entry in stored.items()}

    def _run_modules(self: Runtime, info: DatabaseInfo, flag: str, modules: list[str]) -> None:
        with self.setup_lock(info.version):
            self.stop_database(info.name)
            self._run_odoo_once(
                info.version,
                info.name,
                info.enterprise,
                [flag, ",".join(modules), *demo_flags(info.version, info.demo_data)],
            )

    def _run_odoo_once(
        self: Runtime, version: str, name: str, enterprise: bool, args: list[str]
    ) -> None:
        self.prepare_version(version)
        job = self.odoo_job(version, name, enterprise, [*args, "--stop-after-init"])
        ok, output = self.engine.run_odoo(job)
        if not ok:
            raise OdooError(f"Odoo failed:\n{tail(output)}")

    def _holds_odoo(self: Runtime, name: str) -> bool:
        try:
            self.installed_modules(name)
        except OdooError:
            return False
        return True

    def _drop_quietly(self: Runtime, name: str) -> None:
        with contextlib.suppress(OdooError, OSError):
            self.drop_database(name)

    def _copy_files(self: Runtime, name: str, copy: str) -> None:
        source = self.filestore(name)
        if source.is_dir():
            shutil.copytree(source, self.filestore(copy))

    def _discover(self: Runtime, name: str) -> DatabaseInfo | None:
        """A database the catalog never saw, read from the database itself."""
        info = self._unknown(name)
        try:
            rows = self.psql(
                name, "SELECT latest_version FROM ir_module_module WHERE name = 'base'"
            )
            apps = self.psql(
                name,
                "SELECT name FROM ir_module_module WHERE state = 'installed' AND application "
                "ORDER BY name",
            )
        except OdooError:
            return None
        version = OdooVersion.from_module_version(rows[0]) if rows else None
        label = f"{info.label}: {', '.join(apps)}" if apps else info.label
        return info.model_copy(
            update={
                "version": str(version) if version else info.version,
                "label": label,
                "modules": apps,
            }
        )

    def _unknown(self: Runtime, name: str) -> DatabaseInfo:
        decoded = DbName.parse(name)
        return DatabaseInfo(
            name=name,
            label=f"Auto {decoded.version}".strip(),
            version=decoded.version,
            modules=[],
            demo_data=bool(decoded.demo_data),
            enterprise=bool(decoded.enterprise),
            auto=True,
            created_at=0,
            last_used=0,
        )

    def _database_sizes(self: Runtime) -> list[tuple[str, int]]:
        rows = self.psql("postgres", "SELECT datname, pg_database_size(datname) FROM pg_database")
        sizes = []
        for row in rows:
            name, _, size = row.partition("|")
            if name.strip().startswith(DB_PREFIX):
                sizes.append((name.strip(), int(size) if size.strip().isdigit() else 0))
        return sizes

    def _numbered_name(self: Runtime, version: str) -> str:
        return f"{number_prefix(version)}{self._next_number(version)}"

    def _next_number(self: Runtime, version: str) -> int:
        prefix = number_prefix(version)
        numbers = [
            int(rest)
            for name in [*self.databases(), *self.load_catalog()]
            if name.startswith(prefix) and (rest := name.removeprefix(prefix)).isdigit()
        ]
        return max(numbers, default=0) + 1

    def _save_info(self: Runtime, info: DatabaseInfo) -> None:
        entry = info.stored()
        self._edit_catalog(lambda stored: stored.__setitem__(info.name, entry))

    def _catalog_path(self: Runtime) -> Path:
        return self.state_dir() / CATALOG

    def _edit_catalog(self: Runtime, change: Any) -> None:
        edit_json(self._catalog_path(), self.state_dir() / "catalog.lock", change)


def _refuse_protected(info: DatabaseInfo) -> None:
    if info.protected:
        raise OdooError(
            f'"{info.label}" is kept as it is. Turn off "Don\'t change this database" first.'
        )
