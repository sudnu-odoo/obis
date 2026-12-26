"""A project's context, read by every session of the project (like a Claude
Desktop project): the person's instructions, files, and the client's own
customizations (a Studio export or custom modules).

```text
<root>/<Project>/.context/
    description.md what the project is about, shown under its name
    instructions.md
    memory.md      what the assistant learned about the client, across sessions
    project.json   settings (the client's databases, linked module folders)
    attachments/   files, as uploaded
    modules/       uploaded modules (a Studio export, a zip), as given
```
"""

import contextlib
import hashlib
import shutil
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from obis.core import attachments
from obis.core.fsutil import write_atomic
from obis.core.workspace import Workspace
from obis.runtime.database_names import DbName
from obis.runtime.models import CamelModel

DIR = ".context"
INSTRUCTIONS = "instructions.md"
DESCRIPTION = "description.md"
MODULES = "modules"
MEMORY = "memory.md"
SETTINGS = "project.json"
INFO = ".import.json"
MANIFEST = "__manifest__.py"
SEARCH_DEPTH = 3
NO_MODULE = "No Odoo module there: a module is a folder with a __manifest__.py."

ModuleSource = Literal["studio", "module"]
"""Made with Studio (data only), or a custom module (may hold Python)."""
Customization = Literal["clientModules", "studio"]
"""What the client gave the project, installed per database."""


class ContextFile(CamelModel):
    name: str
    """As uploaded, e.g. "quotation.pdf"."""
    bytes: int


class ContextModule(CamelModel):
    name: str
    source: ModuleSource
    path: str | None = None
    """Where a custom module was imported from."""


class ModuleFolder(CamelModel):
    """A linked folder and the modules used from it."""

    path: str
    modules: list[str]


class ProjectContext(CamelModel):
    description: str
    """What the project is about, in the person's words."""
    instructions: str
    memory: str
    """What the assistant keeps about the client from one session to the next."""
    databases: list[str]
    """The project's local databases (they install its modules)."""
    module_folders: list[ModuleFolder]
    """Folders of the client's custom modules (an Odoo.sh repository), linked."""
    files: list[ContextFile]
    modules: list[ContextModule]


class _FolderSetting(BaseModel):
    path: str
    left_out: list[str] = Field(default_factory=list)
    """Modules of the folder not used."""


class _Settings(BaseModel):
    databases: list[str] = Field(default_factory=list)
    default_database: str | None = None
    """The database new chats use; the first one when unset."""
    without_client_modules: list[str] = Field(default_factory=list)
    """Databases that do not get the client modules. Listing the exceptions keeps
    older projects, where every database got everything, as they were."""
    without_studio: list[str] = Field(default_factory=list)
    module_folders: list[_FolderSetting] = Field(default_factory=list)

    def to_json(self) -> str:
        return self.model_dump_json(indent=2, exclude_defaults=True)


@dataclass(frozen=True)
class LinkedDatabase:
    """One of the project's databases and what it gets installed."""

    name: str
    is_default: bool
    client_modules: bool
    studio: bool


@dataclass(frozen=True)
class ProjectModule:
    """A module the client gave the project, as databases install it."""

    name: str
    customization: Customization
    dir: Path
    """The folder Odoo installs it from: where it is linked from, or its upload."""
    stamp: str
    """Changes whenever one of its files is added, removed or changed."""


def dir(ws: Workspace, project: str) -> Path:
    """The project's context folder; it may not exist yet (see `create_dir`)."""
    return ws.project_dir(project) / DIR


def create_dir(ws: Workspace, project: str) -> Path:
    """Create the project's context folder, so the assistant can be given it and
    write its memory there."""
    folder = dir(ws, project)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def modules_dir(ws: Workspace, project: str) -> Path:
    return dir(ws, project) / MODULES


def files_dir(ws: Workspace, project: str) -> Path:
    return dir(ws, project) / attachments.FOLDER


def read(ws: Workspace, project: str) -> ProjectContext:
    root = dir(ws, project)
    settings = _settings(root)
    return ProjectContext(
        description=_text(root / DESCRIPTION),
        instructions=_text(root / INSTRUCTIONS),
        memory=_text(root / MEMORY),
        databases=settings.databases,
        module_folders=[
            ModuleFolder(path=f.path, modules=_folder_modules(f)) for f in settings.module_folders
        ],
        files=_context_files(root / attachments.FOLDER),
        modules=_uploaded_modules(root / MODULES),
    )


def _context_files(folder: Path) -> list[ContextFile]:
    files = [
        ContextFile(name=entry.name, bytes=_size(entry))
        for entry in _entries(folder)
        # A PDF's layout picture goes with its text.
        if entry.is_file() and not entry.name.endswith(attachments.LAYOUT_SUFFIX)
    ]
    return sorted(files, key=lambda f: f.name)


def _uploaded_modules(folder: Path) -> list[ContextModule]:
    modules = [_uploaded_module(e) for e in _entries(folder) if (e / MANIFEST).is_file()]
    return sorted(modules, key=lambda m: m.name)


def _uploaded_module(module: Path) -> ContextModule:
    try:
        info = ContextModule.model_validate_json((module / INFO).read_bytes())
    except (OSError, ValidationError):
        return ContextModule(name=module.name, source=_source_of(module))
    return info.model_copy(update={"name": module.name})


def _entries(folder: Path) -> list[Path]:
    """The entries of a folder; none when it does not exist yet."""
    try:
        return list(folder.iterdir())
    except FileNotFoundError:
        return []


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _settings(root: Path) -> _Settings:
    try:
        return _Settings.model_validate_json((root / SETTINGS).read_bytes())
    except (OSError, ValidationError):
        return _Settings()


def _edit_settings(ws: Workspace, project: str, change: Callable[[_Settings], None]) -> None:
    root = create_dir(ws, project)
    settings = _settings(root)
    change(settings)
    write_atomic(root / SETTINGS, settings.to_json())


def memory_file(ws: Workspace, project: str) -> Path:
    """The file the assistant adds what it learns about the client to."""
    return dir(ws, project) / MEMORY


def set_memory(ws: Workspace, project: str, text: str) -> None:
    write_atomic(create_dir(ws, project) / MEMORY, text.strip())


def forget_memory(ws: Workspace, project: str, line: str) -> None:
    file = create_dir(ws, project) / MEMORY
    kept = [kept for kept in _text(file).splitlines() if kept.strip() != line.strip()]
    write_atomic(file, "\n".join(kept).strip())


def set_description(ws: Workspace, project: str, text: str) -> None:
    write_atomic(create_dir(ws, project) / DESCRIPTION, text.strip())


def set_instructions(ws: Workspace, project: str, text: str) -> None:
    write_atomic(create_dir(ws, project) / INSTRUCTIONS, text.strip())


def linked_databases(ws: Workspace, project: str) -> list[LinkedDatabase]:
    """The project's databases in order, with the default one and what each gets."""
    s = _settings(dir(ws, project))
    default = s.default_database if s.default_database in s.databases else None
    default = default or (s.databases[0] if s.databases else None)
    return [
        LinkedDatabase(
            name=name,
            is_default=name == default,
            client_modules=name not in s.without_client_modules,
            studio=name not in s.without_studio,
        )
        for name in s.databases
    ]


def link_database(ws: Workspace, project: str, database: str) -> None:
    """Add a database to the project, with every customization. A database belongs
    to one project."""
    if not database.strip():
        raise ValueError("Choose a database.")
    owner = owner_of(ws, database)
    if owner is not None and owner != project:
        raise ValueError(f"This database belongs to the project {owner}.")

    def add(s: _Settings) -> None:
        if database not in s.databases:
            s.databases.append(database)

    _edit_settings(ws, project, add)


def owner_of(ws: Workspace, database: str) -> str | None:
    """The project a database belongs to, if any."""
    for project in projects(ws):
        if database in _settings(dir(ws, project)).databases:
            return project
    return None


def projects(ws: Workspace) -> list[str]:
    """The projects in the sidebar's order, without the group of chats outside
    projects that `Workspace.list` puts first under an empty name."""
    return [p.name for p in ws.list() if p.name]


def unlink_database(ws: Workspace, project: str, database: str) -> None:
    """The database stays; the project no longer uses it."""

    def remove(s: _Settings) -> None:
        s.databases = [d for d in s.databases if d != database]
        s.without_client_modules = [d for d in s.without_client_modules if d != database]
        s.without_studio = [d for d in s.without_studio if d != database]
        if s.default_database == database:
            s.default_database = None

    _edit_settings(ws, project, remove)


def set_default_database(ws: Workspace, project: str, database: str) -> None:
    """Make one of the project's databases the one new chats use."""
    if not any(d.name == database for d in linked_databases(ws, project)):
        raise ValueError("This database is not one of the project's.")
    _edit_settings(ws, project, lambda s: setattr(s, "default_database", database))


def set_included(
    ws: Workspace, project: str, database: str, customization: Customization, included: bool
) -> None:
    """Set whether a database of the project gets a customization."""

    def change(s: _Settings) -> None:
        field = "without_client_modules" if customization == "clientModules" else "without_studio"
        without = [d for d in getattr(s, field) if d != database]
        setattr(s, field, without if included else [*without, database])

    _edit_settings(ws, project, change)


def _folder_modules(folder: _FolderSetting) -> list[str]:
    """The modules found in a linked folder, less those left out."""
    found = (m.name for m in _find_modules(Path(folder.path), SEARCH_DEPTH))
    return [name for name in found if name not in folder.left_out]


def add_module_folder(ws: Workspace, project: str, path: Path) -> ModuleFolder:
    """Link a folder of the client's modules (one module or a repository of them): it
    is read and installed where it is, so the project follows the repository."""
    if not path.is_dir():
        raise ValueError("Choose the folder of the custom modules.")
    setting = _FolderSetting(path=str(path.resolve()))
    modules = _folder_modules(setting)
    if not modules:
        raise ValueError(NO_MODULE)

    def link(s: _Settings) -> None:
        s.module_folders = [f for f in s.module_folders if f.path != setting.path]
        s.module_folders.append(setting)

    _edit_settings(ws, project, link)
    return ModuleFolder(path=setting.path, modules=modules)


def remove_module_folder(ws: Workspace, project: str, path: str) -> None:
    def unlink(s: _Settings) -> None:
        s.module_folders = [f for f in s.module_folders if f.path != path]

    _edit_settings(ws, project, unlink)


def leave_out_module(ws: Workspace, project: str, path: str, module: str) -> None:
    """Stop using one module of a linked folder (it stays on the disk)."""

    def leave_out(s: _Settings) -> None:
        folder = next((f for f in s.module_folders if f.path == path), None)
        if folder is not None and module not in folder.left_out:
            folder.left_out.append(module)

    _edit_settings(ws, project, leave_out)


def _linked_modules(root: Path) -> list[tuple[str, Path]]:
    """The linked folders' modules, in their order, less those left out and repeated."""
    found: dict[str, Path] = {}
    for folder in _settings(root).module_folders:
        for module in _find_modules(Path(folder.path), SEARCH_DEPTH):
            if module.name not in folder.left_out and module.name not in found:
                found[module.name] = module
    return list(found.items())


def project_modules(ws: Workspace, project: str) -> list[ProjectModule]:
    """Every module the client gave the project: the linked ones, where they are,
    and the uploaded ones."""
    modules = [
        ProjectModule(name, "clientModules", folder, _fingerprint(folder))
        for name, folder in _linked_modules(dir(ws, project))
    ]
    uploaded = modules_dir(ws, project)
    for m in read(ws, project).modules:
        folder = uploaded / m.name
        customization: Customization = "clientModules" if m.source == "module" else "studio"
        modules.append(ProjectModule(m.name, customization, folder, _fingerprint(folder)))
    return modules


def client_module_dirs(ws: Workspace, project: str) -> list[Path]:
    """The folders of the project's client modules, linked and uploaded."""
    linked = [folder for _, folder in _linked_modules(dir(ws, project))]
    uploaded = modules_dir(ws, project)
    own = [uploaded / m.name for m in read(ws, project).modules if m.source == "module"]
    return linked + own


def _fingerprint(folder: Path) -> str:
    """A hash of every file's path, size and modification time under `folder`."""
    if not folder.is_dir():
        raise ValueError(f"reading {folder}: not a folder")
    files: list[tuple[str, int, int]] = []
    for path in folder.rglob("*"):
        if path.is_file():
            stat = path.stat()
            files.append((str(path.relative_to(folder)), stat.st_size, stat.st_mtime_ns))
    return hashlib.blake2b(repr(sorted(files)).encode(), digest_size=8).hexdigest()


def add_file(ws: Workspace, project: str, path: Path) -> ContextFile:
    """Add any file to the project, kept exactly as uploaded."""
    name = attachments.keep(create_dir(ws, project), path)
    return ContextFile(name=name, bytes=_size(files_dir(ws, project) / name))


def remove_file(ws: Workspace, project: str, name: str) -> None:
    name = plain_name(name)
    folder = files_dir(ws, project)
    try:
        (folder / name).unlink()
    except FileNotFoundError:
        raise ValueError("That file is not among the project's.") from None
    if name.endswith(".md"):
        (folder / attachments.layout_of(name.removesuffix(".md"))).unlink(missing_ok=True)


def import_studio(ws: Workspace, project: str, path: Path) -> list[ContextModule]:
    """Import the client's Studio export (a .zip, or its folder). It replaces the
    previous export: Studio exports all customizations at once."""
    old = [m.name for m in read(ws, project).modules if m.source == "studio"]
    imported = _import(ws, project, path, "studio")
    for name in old:
        if all(m.name != name for m in imported):
            remove_module(ws, project, name)
    return imported


def import_modules(ws: Workspace, project: str, path: Path) -> list[ContextModule]:
    """Add the client's custom modules from a folder (one module, or a repository of
    them); each remembers where it came from."""
    if not path.is_dir():
        raise ValueError("Choose the folder of the custom modules.")
    return _import(ws, project, path, "module")


def _import(ws: Workspace, project: str, path: Path, kind: ModuleSource) -> list[ContextModule]:
    """Copy the modules found at `path` into the project, as they are."""
    if not path.is_file():
        return _import_from(ws, project, path, kind)
    if path.suffix.lower() != ".zip":
        raise ValueError("Choose a Studio export (.zip) or a folder of modules.")
    # The unzipped files are the client's: kept inside the project and removed
    # whatever happens.
    with _staged(create_dir(ws, project) / "unzip") as unpacked:
        try:
            with zipfile.ZipFile(path) as archive:
                archive.extractall(unpacked)
        except (zipfile.BadZipFile, OSError) as error:
            raise ValueError("Could not open the zip.") from error
        return _import_from(ws, project, unpacked, kind)


def _import_from(
    ws: Workspace, project: str, source: Path, kind: ModuleSource
) -> list[ContextModule]:
    found = _find_modules(source, SEARCH_DEPTH)
    if not found:
        raise ValueError(NO_MODULE)
    target_root = modules_dir(ws, project)
    imported: list[ContextModule] = []
    for module in found:
        target = target_root / module.name
        with _staged(target) as staged:
            _copy_module(module, staged)
            info = ContextModule(
                name=module.name, source=kind, path=str(module) if kind == "module" else None
            )
            write_atomic(staged / INFO, info.model_dump_json(by_alias=True))
            _replace_dir(staged, target)
        imported.append(info)
    return sorted(imported, key=lambda m: m.name)


@contextlib.contextmanager
def _staged(target: Path) -> Iterator[Path]:
    """An empty hidden folder next to `target`, deleted unless `_replace_dir` moves
    it in place: on the same disk, so the move is a rename."""
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".tmp-", dir=target.parent))
    try:
        yield staged
    finally:
        shutil.rmtree(staged, ignore_errors=True)


def _replace_dir(staged: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    staged.rename(target)


def remove_module(ws: Workspace, project: str, name: str) -> None:
    folder = modules_dir(ws, project) / plain_name(name)
    if not folder.is_dir():
        raise ValueError("That module is not among the project's.")
    shutil.rmtree(folder)


def prompt(ws: Workspace, project: str) -> str | None:
    """What the AI is told with each message of the project's sessions, or None
    for a session without a project."""
    if not project.strip():
        return None
    ctx = read(ws, project)
    root = dir(ws, project)
    lines = [f"[Project context, for every session of this project (folder {root}):"]
    if ctx.description:
        lines.append(f"About the project: {ctx.description}")
    if ctx.instructions:
        lines.append(f"Instructions: {ctx.instructions}")
    versions = sorted(
        {v for d in linked_databases(ws, project) if (v := DbName.parse(d.name).version)}
    )
    if versions:
        lines.append(
            f"Odoo versions of the project's databases: {', '.join(versions)}. A session is about "
            "the version of its own database, which can change; the project has no fixed version "
            "or hosting."
        )
    if ctx.files:
        names = ", ".join(f.name for f in ctx.files)
        lines.append(
            f"Files in {attachments.FOLDER}/: {names} (read one when the question needs it)."
        )
    if ctx.modules:
        names = ", ".join(_module_label(m) for m in ctx.modules)
        lines.append(
            f"The client's customizations, in {MODULES}/: {names}. They are part of the "
            "client's Odoo: check them (fields, views, automations, overrides) before saying "
            "what exists or proposing a change, and say when a request touches one."
        )
    lines.extend(
        f"The client's custom modules in {folder.path}: {', '.join(folder.modules)}. Read them "
        "there before saying what exists or proposing a change."
        for folder in ctx.module_folders
    )
    memory = root / MEMORY
    if ctx.memory:
        lines.append(f"Project memory ({memory}):\n{ctx.memory}")
    else:
        lines.append(f"Project memory: {memory} (empty).")
    lines.append(
        "When the person or their files told you something new about this client that will help "
        "the next sessions (a rule, a decision taken, their words for things), save it to the "
        "project memory (Edit or Write that file) before your final answer: up to 3 short new "
        'lines, "- ...". Not what Odoo does, what you advised, or what a question was about: '
        "then leave the memory alone, the person is waiting. Skip what it already says; never "
        "customer records or personal data."
    )
    return "\n".join(lines) + "]"


def _module_label(module: ContextModule) -> str:
    return f"{module.name} (Studio)" if module.source == "studio" else module.name


def plain_name(name: str) -> str:
    if not name or "/" in name or "\\" in name or name in ("..", "."):
        raise ValueError("Invalid name.")
    return name


def _find_modules(folder: Path, depth: int) -> list[Path]:
    """Module folders under `folder` (a folder with a __manifest__.py), not looking
    inside a module or into hidden folders."""
    if (folder / MANIFEST).is_file():
        return [folder]
    if depth == 0:
        return []
    try:
        children = sorted(folder.iterdir())
    except OSError:
        return []
    return [
        module
        for child in children
        if child.is_dir() and not child.name.startswith(".")
        for module in _find_modules(child, depth - 1)
    ]


def _source_of(module: Path) -> ModuleSource:
    """A module without Python code is data only, as Studio makes them."""
    has_python = any(
        p.is_file() and p.suffix == ".py" and p.name not in (MANIFEST, "__init__.py")
        for p in module.rglob("*.py")
    )
    return "module" if has_python else "studio"


def _copy_module(source: Path, target: Path) -> None:
    """Copy a module as it is, less caches and hidden folders."""

    def left_out(folder: str, names: list[str]) -> set[str]:
        return {name for name in names if _is_left_out(Path(folder) / name, name.lower())}

    shutil.copytree(source, target, ignore=left_out, copy_function=shutil.copy, dirs_exist_ok=True)


def _is_left_out(path: Path, lower: str) -> bool:
    if path.is_dir():
        return lower.startswith(".") or lower == "__pycache__"
    return lower.endswith(".pyc")
