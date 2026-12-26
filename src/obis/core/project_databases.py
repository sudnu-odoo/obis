"""A project's databases: the local Odoo databases that belong to one project, what
each gets installed, and how a chat of the project gets one ready.

The client's customizations come in two kinds, "clientModules" and "studio"; a
database gets either, both or none. A module that cannot work on a database is left
out so the others still install, and nothing is ever uninstalled.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, Field

from obis.core import project_context
from obis.core.fsutil import write_atomic
from obis.core.workspace import DATABASE_OWNER
from obis.runtime.databases import DatabaseInfo, NewDatabase
from obis.runtime.errors import OdooError
from obis.runtime.models import CamelModel

if TYPE_CHECKING:
    from obis.core.workspace import Workspace
    from obis.runtime.runtime import Runtime

CLIENT_MODULES = "clientModules"
STUDIO = "studio"
PROGRESS_FILE = "odoo-progress.txt"
"""In a chat's folder: what its Odoo action waits for, while it waits."""
NEEDS_DATABASE_FILE = "odoo-needs-database.txt"
"""In a chat's folder: the version the AI asked for when there was no database."""
CODE_SUFFIXES = {".py", ".xml", ".js", ".csv", ".scss", ".css", ".html"}

_MANIFEST_VERSION = re.compile(
    r"""['"]version['"]\s*:\s*['"](?:saas~)?(\d{1,2}\.\d)\.\d+\.\d+\.\d+['"]"""
)
_DEPENDS = re.compile(r"""['"]depends['"]\s*:\s*\[([^\]]*)\]""")
_NAME = re.compile(r"""['"]([\w.]+)['"]""")


class MissingDependency(BaseModel):
    kind: Literal["missingDependency"] = "missingDependency"
    module: str


class OtherVersion(BaseModel):
    kind: Literal["otherVersion"] = "otherVersion"
    version: str


class OdooRefused(BaseModel):
    kind: Literal["odooError"] = "odooError"
    log: str


CantInstallReason = Annotated[
    MissingDependency | OtherVersion | OdooRefused, Field(discriminator="kind")
]


class UpToDate(BaseModel):
    kind: Literal["upToDate"] = "upToDate"


class UpdateReady(BaseModel):
    kind: Literal["updateReady"] = "updateReady"


class NotInstalled(BaseModel):
    kind: Literal["notInstalled"] = "notInstalled"


class CantInstall(BaseModel):
    kind: Literal["cantInstall"] = "cantInstall"
    reason: CantInstallReason


class RemovedFromFolder(BaseModel):
    kind: Literal["removedFromFolder"] = "removedFromFolder"


ModuleState = Annotated[
    UpToDate | UpdateReady | NotInstalled | CantInstall | RemovedFromFolder,
    Field(discriminator="kind"),
]
_SEVERITY = ["upToDate", "removedFromFolder", "updateReady", "notInstalled", "cantInstall"]


class ModuleStatus(CamelModel):
    name: str
    state: ModuleState


class NewProjectDatabase(CamelModel):
    label: str
    version: str
    enterprise: bool
    demo_data: bool
    apps: list[str]
    client_modules: bool
    studio: bool


class ProjectDatabase(CamelModel):
    name: str
    label: str
    version: str
    enterprise: bool
    is_default: bool
    client_modules: bool
    studio: bool
    running: bool
    last_used: int
    chats: int
    module_states: list[ModuleStatus]
    studio_state: ModuleState | None
    size_bytes: int
    custom_lines: int


class VersionGuess(BaseModel):
    """{"kind": "unknown"} | {"kind": "one", "versions": "17.0"} | {"kind": "mixed", ...}"""

    kind: Literal["unknown", "one", "mixed"]
    versions: str | list[str] | None = None

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:
        return super().model_dump(**kwargs, exclude_none=True)


class NoDatabaseYet(OdooError):  # noqa: N818
    """The AI needed Odoo and the session has no database: the person picks a version."""

    def __init__(self) -> None:
        super().__init__(
            "This session has no Odoo database yet. The app now asks the user which Odoo "
            "version to create it in: stop here, tell the user to pick a version below, and "
            "continue once they say the database is ready."
        )


@dataclass(frozen=True)
class CreatingDatabase:
    version: str
    label: str

    def __str__(self) -> str:
        return f"Creating database {self.version} named {self.label}…"


@dataclass(frozen=True)
class InstallingModules:
    done: int
    total: int

    def __str__(self) -> str:
        return f"Installing custom modules… {self.done} of {self.total}"


Preparing = CreatingDatabase | InstallingModules
Progress = Callable[[Preparing], None]


def _ignore(_: Preparing) -> None:
    pass


@dataclass
class InstallRecord:
    """The stamp of every module when the app installed or updated it, and why a
    module could not be: Odoo only says what is installed."""

    installed: dict[str, str] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, ws: Workspace, project: str, database: str) -> InstallRecord:
        try:
            stored = json.loads(_record_path(ws, project, database).read_text())
        except (OSError, ValueError):
            return cls()
        return cls(stored.get("installed", {}), stored.get("failed", {}))

    def save(self, ws: Workspace, project: str, database: str) -> None:
        path = _record_path(ws, project, database)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(
            path, json.dumps({"installed": self.installed, "failed": self.failed}, indent=2)
        )

    def done(self, module: str, stamp: str) -> None:
        self.installed[module] = stamp
        self.failed.pop(module, None)


def _record_path(ws: Workspace, project: str, database: str) -> Path:
    return project_context.dir(ws, project) / "databases" / f"{database}.json"


def create_session_database(
    ws: Workspace,
    chat: str,
    runtime: Runtime,
    version: str,
    demo_data: bool,
    *,
    apps: Sequence[str] = (),
    progress: Progress = _ignore,
) -> str:
    """Make the session's database in the version the person picked: a new database of
    the project (with its customizations) or, outside projects, a standard one. The
    apps known to be needed are given at once: a database already holding them may be
    ready to copy."""
    project = ws.project_of(chat)
    if not project.strip():
        progress(CreatingDatabase(version, f"Odoo {version}"))
        name = runtime.database_for_version(version, list(apps), demo_data)
    else:
        enterprise = runtime.enterprise_available(version)
        new = _first_database(ws, project, version, demo_data, enterprise=enterprise)
        new = new.model_copy(update={"apps": list(apps)})
        progress(CreatingDatabase(version, new.label))
        name = _create_reporting(ws, project, new, runtime, progress)
    use_database(ws, chat, name, runtime)
    return name


def use_database(ws: Workspace, chat: str, database: str | None, runtime: Runtime) -> None:
    """Choose the session's database (None = Auto). The session is about that database's
    Odoo version from then on: a project can hold databases of several versions."""
    ws.set_database(chat, database)
    version = runtime.database_version(database) if database else ""
    if version:
        ws.set_version(chat, version)


def database_for_odoo(
    ws: Workspace, chat: str, runtime: Runtime, progress: Progress = _ignore
) -> str | None:
    """The database the AI's Odoo action uses: the chat's own, else the project's
    default (`NoDatabaseYet` when the project has none), with missing client modules
    installed first. Outside projects: the chat's database when it has customizations
    of its own, else `None` (the caller picks one by version)."""
    project = ws.project_of(chat)
    if not project.strip():
        return _loose_chat_database(ws, chat, runtime, progress)
    database = _chat_database(ws, project, chat, runtime)
    if not runtime.is_protected(database.name):
        _install_customizations(
            ws, project, database, runtime, Updates.MISSING_ONLY, progress=progress
        )
    return database.name


def database_in_use(ws: Workspace, chat: str, runtime: Runtime) -> str | None:
    """The database `database_for_odoo` would use, without making or changing anything."""
    current = ws.session(chat).database
    project = ws.project_of(chat)
    existing = runtime.databases()
    if current in existing or not project.strip():
        return current if current in existing else None
    linked = [d for d in project_context.linked_databases(ws, project) if d.name in existing]
    chosen = next((d for d in linked if d.is_default), linked[0] if linked else None)
    return chosen.name if chosen else None


def list_databases(ws: Workspace, project: str, runtime: Runtime) -> list[ProjectDatabase]:
    """The project's databases that still exist, with where each client module stands."""
    existing = runtime.databases()
    try:
        sizes = {d.name: d.size_bytes for d in runtime.list_databases()}
    except (OdooError, OSError):
        sizes = {}
    modules = project_context.project_modules(ws, project)
    chats = [s.database for p in ws.list() if p.name == project for s in p.sessions]
    return [
        _project_database(
            ws,
            project,
            linked,
            runtime,
            modules=modules,
            chats=chats,
            size=sizes.get(linked.name, 0),
        )
        for linked in project_context.linked_databases(ws, project)
        if linked.name in existing
    ]


def details(ws: Workspace, project: str, database: str, runtime: Runtime) -> ProjectDatabase:
    for found in list_databases(ws, project, runtime):
        if found.name == database:
            return found
    raise OdooError(f"{database} is not one of the project's databases.")


def create(ws: Workspace, project: str, new: NewProjectDatabase, runtime: Runtime) -> str:
    """Make a database in the project and install what it should get."""
    return _create_reporting(ws, project, new, runtime, _ignore)


def set_default(ws: Workspace, project: str, database: str) -> None:
    project_context.set_default_database(ws, project, database)


def delete(ws: Workspace, project: str, database: str, runtime: Runtime) -> None:
    if not any(d.name == database for d in project_context.linked_databases(ws, project)):
        raise OdooError("This database is not one of the project's.")
    runtime.delete_database(database)
    project_context.unlink_database(ws, project, database)


def install_on(
    ws: Workspace, project: str, databases: list[str], customization: str, runtime: Runtime
) -> None:
    """Install a customization on some databases; changed modules are updated too."""
    for name in databases:
        project_context.set_included(ws, project, name, customization, True)
    errors = []
    for name in databases:
        try:
            linked = _linked(ws, project, name)
            _install_customizations(ws, project, linked, runtime, Updates.ALSO_CHANGED)
        except (OdooError, OSError, ValueError) as error:
            errors.append(f"{name}: {error}")
    if errors:
        raise OdooError("\n".join(errors))


def install_on_all(ws: Workspace, project: str, runtime: Runtime) -> None:
    errors = []
    for linked in project_context.linked_databases(ws, project):
        try:
            _install_customizations(ws, project, linked, runtime, Updates.MISSING_ONLY)
        except (OdooError, OSError, ValueError) as error:
            errors.append(f"{linked.name}: {error}")
    if errors:
        raise OdooError("\n".join(errors))


def own_customizations(ws: Workspace, database: str) -> str:
    """The owner under which a database outside projects gets customizations."""
    project = project_context.owner_of(ws, database)
    if project is not None:
        raise OdooError(f"This database belongs to the project {project}.")
    owner = f"{DATABASE_OWNER}{database}"
    project_context.link_database(ws, owner, database)
    return owner


def owners(ws: Workspace) -> dict[str, str]:
    """Every database that belongs to a project, with its project."""
    found: dict[str, str] = {}
    for project in project_context.projects(ws):
        for linked in project_context.linked_databases(ws, project):
            found.setdefault(linked.name, project)
    return dict(sorted(found.items()))


def give_shared_databases_one_project(ws: Workspace) -> list[str]:
    """Older versions let a database be in several projects: keep it in the first."""
    owner_of: dict[str, str] = {}
    notes = []
    for project in project_context.projects(ws):
        for linked in project_context.linked_databases(ws, project):
            if linked.name in owner_of:
                project_context.unlink_database(ws, project, linked.name)
                notes.append(
                    f"{linked.name} now belongs only to the project {owner_of[linked.name]}; "
                    f"it was removed from {project}."
                )
            else:
                owner_of[linked.name] = project
    return notes


def client_modules_version(ws: Workspace, project: str) -> VersionGuess:
    """The Odoo version the client modules' manifests are written for."""
    versions = sorted(
        {
            v
            for folder in project_context.client_module_dirs(ws, project)
            if (v := odoo_version(_manifest(folder)))
        }
    )
    if not versions:
        return VersionGuess(kind="unknown")
    if len(versions) == 1:
        return VersionGuess(kind="one", versions=versions[0])
    return VersionGuess(kind="mixed", versions=versions)


def delete_project(ws: Workspace, project: str, runtime: Runtime) -> None:
    """Delete the project and its databases: they belong to no other project."""
    errors = []
    for linked in project_context.linked_databases(ws, project):
        try:
            runtime.delete_database(linked.name)
        except (OdooError, OSError, ValueError) as error:
            errors.append(f"{linked.name}: {error}")
    try:
        ws.delete_project(project)
    except (OdooError, OSError, ValueError) as error:
        errors.append(str(error))
    if errors:
        raise OdooError("\n".join(errors))


def odoo_version(manifest: str) -> str | None:
    """ "17.0" from "17.0.1.2.0" or "saas~17.4.1.0.0"; a plain "1.0" names none."""
    match = _MANIFEST_VERSION.search(manifest)
    return match[1] if match else None


def _depends(manifest: str) -> list[str]:
    match = _DEPENDS.search(manifest)
    return _NAME.findall(match[1]) if match else []


def _manifest(folder: Path) -> str:
    try:
        return (folder / "__manifest__.py").read_text()
    except OSError:
        return ""


class Updates(Enum):
    """Whether installing also updates changed modules: only when the person asks."""

    MISSING_ONLY = auto()
    ALSO_CHANGED = auto()


@dataclass(frozen=True)
class _Target:
    """What a database offers a client module: what it may depend on, and its version."""

    version: str
    available: list[str]


def _blocker(module: Any, target: _Target) -> MissingDependency | OtherVersion | None:
    manifest = _manifest(module.dir)
    version = odoo_version(manifest)
    if version and version != target.version:
        return OtherVersion(version=version)
    missing = next((d for d in _depends(manifest) if d not in target.available), None)
    return MissingDependency(module=missing) if missing else None


def _states(
    wanted: list[Any], installed: list[str], record: InstallRecord, target: _Target
) -> list[ModuleStatus]:
    statuses = [
        ModuleStatus(name=m.name, state=_state(m, installed, record, target)) for m in wanted
    ]
    wanted_names = {m.name for m in wanted}
    statuses += [
        ModuleStatus(name=name, state=RemovedFromFolder())
        for name in sorted(record.installed)
        if name in installed and name not in wanted_names
    ]
    return statuses


def _state(module: Any, installed: list[str], record: InstallRecord, target: _Target) -> Any:
    if module.name in installed:
        stamp = record.installed.get(module.name)
        # Installed before the app kept records: taken as it is now.
        return UpdateReady() if stamp is not None and stamp != module.stamp else UpToDate()
    if reason := _blocker(module, target):
        return CantInstall(reason=reason)
    if module.name in record.failed:
        return CantInstall(reason=OdooRefused(log=record.failed[module.name]))
    return NotInstalled()


def _worse(a: Any, b: Any) -> Any:
    return b if _SEVERITY.index(b.kind) > _SEVERITY.index(a.kind) else a


def _project_database(
    ws: Workspace,
    project: str,
    linked: Any,
    runtime: Runtime,
    *,
    modules: list[Any],
    chats: list[str | None],
    size: int,
) -> ProjectDatabase:
    info = runtime.database_info(linked.name)
    try:
        installed = runtime.installed_modules(linked.name)
    except (OdooError, OSError):
        installed = []
    record = InstallRecord.load(ws, project, linked.name)
    target = _Target(info.version, _available_modules(runtime, info, modules))

    def wanted(kind: str) -> list[Any]:
        return [m for m in modules if m.customization == kind and _gets(linked, kind)]

    studio_states = [s.state for s in _states(wanted(STUDIO), installed, record, target)]
    studio_state = None
    for state in studio_states:
        studio_state = state if studio_state is None else _worse(studio_state, state)
    gotten = [m for m in modules if _gets(linked, m.customization)]
    return ProjectDatabase(
        name=linked.name,
        label=info.label,
        version=info.version,
        enterprise=info.enterprise,
        is_default=linked.is_default,
        client_modules=linked.client_modules,
        studio=linked.studio,
        running=runtime.is_running(linked.name),
        last_used=info.last_used,
        chats=sum(1 for c in chats if c == linked.name),
        module_states=_states(wanted(CLIENT_MODULES), installed, record, target),
        studio_state=studio_state,
        size_bytes=size,
        custom_lines=sum(lines_of_code(m.dir) for m in gotten),
    )


def _create_reporting(
    ws: Workspace, project: str, new: NewProjectDatabase, runtime: Runtime, progress: Progress
) -> str:
    # Customizations come afterwards, once the database knows where they are.
    created = runtime.create_database(
        NewDatabase(
            label=new.label,
            version=new.version,
            modules=new.apps,
            demo_data=new.demo_data,
            enterprise=new.enterprise,
        )
    )
    name = created.name
    project_context.link_database(ws, project, name)
    project_context.set_included(ws, project, name, CLIENT_MODULES, new.client_modules)
    project_context.set_included(ws, project, name, STUDIO, new.studio)
    _install_customizations(
        ws, project, _linked(ws, project, name), runtime, Updates.MISSING_ONLY, progress=progress
    )
    return name


def _loose_chat_database(
    ws: Workspace, chat: str, runtime: Runtime, progress: Progress
) -> str | None:
    name = ws.session(chat).database
    if name is None:
        return None
    owner = f"{DATABASE_OWNER}{name}"
    customized = project_context.dir(ws, owner).exists() and bool(
        project_context.project_modules(ws, owner)
    )
    if not customized or name not in runtime.databases():
        return None
    if runtime.is_protected(name):
        return name
    _install_customizations(
        ws, owner, _linked(ws, owner, name), runtime, Updates.MISSING_ONLY, progress=progress
    )
    return name


def _chat_database(ws: Workspace, project: str, chat: str, runtime: Runtime) -> Any:
    existing = runtime.databases()
    databases = [d for d in project_context.linked_databases(ws, project) if d.name in existing]
    current = ws.session(chat).database
    for linked in databases:
        if linked.name == current:
            return linked
    if not databases:
        raise NoDatabaseYet()
    chosen = next((d for d in databases if d.is_default), databases[0])
    use_database(ws, chat, chosen.name, runtime)
    return chosen


def _first_database(
    ws: Workspace, project: str, version: str, demo_data: bool, *, enterprise: bool
) -> NewProjectDatabase:
    """The client's setup when the client gave customizations, standard Odoo otherwise."""
    customized = bool(project_context.client_module_dirs(ws, project)) or bool(
        project_context.read(ws, project).modules
    )
    return NewProjectDatabase(
        label=f"{project} custom setup" if customized else f"{project} standard",
        version=version,
        enterprise=enterprise,
        demo_data=demo_data,
        apps=[],
        client_modules=True,
        studio=True,
    )


def _linked(ws: Workspace, project: str, database: str) -> Any:
    for linked in project_context.linked_databases(ws, project):
        if linked.name == database:
            return linked
    raise OdooError(f"{database} is not one of the project's databases.")


def _install_customizations(
    ws: Workspace,
    project: str,
    database: Any,
    runtime: Runtime,
    updates: Updates,
    *,
    progress: Progress = _ignore,
) -> None:
    """Put the customizations on the database's addons path, install what it lacks
    and, when asked, update what changed. A module that cannot work is left out."""
    info = runtime.database_info(database.name)
    modules = project_context.project_modules(ws, project)
    target = _Target(info.version, _available_modules(runtime, info, modules))
    workable = [
        m for m in modules if _gets(database, m.customization) and _blocker(m, target) is None
    ]
    runtime.set_extra_addons(database.name, list(dict.fromkeys(m.dir.parent for m in workable)))
    installed = runtime.installed_modules(database.name)
    record = InstallRecord.load(ws, project, database.name)
    missing = [m for m in workable if m.name not in installed]
    changed = []
    for m in (m for m in workable if m.name in installed):
        if m.name not in record.installed:
            record.done(m.name, m.stamp)
        elif record.installed[m.name] != m.stamp:
            changed.append(m)
    failure: OdooError | None = None
    # One module per call: the chat can count them, and one failing stops none.
    for index, module in enumerate(missing, start=1):
        progress(InstallingModules(index, len(missing)))
        result = _run_and_record(
            record, [module], lambda names: runtime.install_missing(database.name, names)
        )
        failure = failure or result
    if updates is Updates.ALSO_CHANGED:
        result = _run_and_record(
            record, changed, lambda names: runtime.update_modules(database.name, names)
        )
        failure = failure or result
    record.save(ws, project, database.name)
    if failure:
        raise failure


def _run_and_record(
    record: InstallRecord, modules: list[Any], run: Callable[[list[str]], None]
) -> OdooError | None:
    if not modules:
        return None
    try:
        run([m.name for m in modules])
    except OdooError as error:
        for m in modules:
            record.failed[m.name] = str(error)
        return error
    for m in modules:
        record.done(m.name, m.stamp)
    return None


def _gets(database: Any, customization: str) -> bool:
    return database.client_modules if customization == CLIENT_MODULES else database.studio


def _available_modules(runtime: Runtime, info: DatabaseInfo, modules: list[Any]) -> list[str]:
    return [
        *runtime.standard_modules(info.version, info.enterprise),
        "base",
        *(m.name for m in modules),
    ]


def lines_of_code(folder: Path) -> int:
    """Non-blank lines in a module's code and data files, the way consultants size it."""
    if not folder.is_dir():
        return 0
    total = 0
    for path in folder.rglob("*"):
        if path.is_file() and path.suffix in CODE_SUFFIXES:
            try:
                total += sum(1 for line in path.read_text().splitlines() if line.strip())
            except (OSError, UnicodeDecodeError):
                continue
    return total
