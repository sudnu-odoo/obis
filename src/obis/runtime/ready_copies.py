"""Ready copies: fresh databases kept aside with their apps installed, so the next
database with the same apps is a copy (under a second) instead of an installation
(over a minute).

They hold only what Odoo installs, never a person's or a client's changes, and are
named outside `specs_`, so no list of the person's databases shows them.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from pydantic import BaseModel

from obis.runtime.database_names import DatabaseSpec, fnv1a
from obis.runtime.errors import OdooError
from obis.runtime.state import edit_json, now_ms, read_json

if TYPE_CHECKING:
    from obis.runtime.runtime import Runtime

PREFIX = "obis_ready_"
CATALOG = "ready-copies.json"
KEPT_PER_VERSION = 6
MAX_AGE_MS = 14 * 24 * 3600 * 1000
"""Demo records are dated around the day of installation, and Enterprise starts to warn
that a database will expire: older copies would show on screenshots."""


class ReadyCopy(BaseModel):
    version: str
    enterprise: bool
    demo_data: bool
    modules: list[str]
    created_at: int
    last_used: int

    def serves(self, spec: DatabaseSpec) -> bool:
        """Whether a database of `spec` can start from it: nothing it did not ask for."""
        return (self.version, self.enterprise, self.demo_data) == (
            spec.version,
            spec.enterprise,
            spec.demo_data,
        ) and set(self.modules) <= set(spec.modules)


class ReadyCopies:
    """Used under the version's `setup_lock`: copies are made and read one at a time."""

    def __init__(self, runtime: Runtime) -> None:
        self._runtime = runtime

    def start(self, name: str, spec: DatabaseSpec) -> list[str] | None:
        """Make the database `name` from the closest copy and give the apps it has;
        `None`, and no database, when there is no copy to start from."""
        self._drop_outdated(spec.version)
        usable = {n: c for n, c in self._stored().items() if c.serves(spec)}
        if not usable:
            return None
        closest = max(usable, key=lambda n: (len(usable[n].modules), usable[n].last_used))
        try:
            self._runtime.copy_database(closest, name)
        except (OdooError, OSError):
            self._drop(closest)
            return None
        self._store(closest, usable[closest].model_copy(update={"last_used": now_ms()}))
        return usable[closest].modules

    def keep(self, name: str, spec: DatabaseSpec) -> None:
        """Keep a copy of the freshly installed `name`. Saves time later, so failing to
        is no reason to fail now."""
        copy = _name(spec)
        if copy in self._stored():
            return
        with contextlib.suppress(OdooError, OSError):
            self._drop(copy)
            self._runtime.copy_database(name, copy)
            self._store(
                copy,
                ReadyCopy(
                    version=spec.version,
                    enterprise=spec.enterprise,
                    demo_data=spec.demo_data,
                    modules=spec.modules,
                    created_at=now_ms(),
                    last_used=now_ms(),
                ),
            )
            self._drop_least_used(spec.version)

    def forget_version(self, version: str) -> None:
        for name, copy in self._stored().items():
            if copy.version == version:
                self._drop(name)

    def _drop_outdated(self, version: str) -> None:
        """Copies too old, or installed from a source updated since."""
        oldest = max(self._runtime.source_updated_at(version), now_ms() - MAX_AGE_MS)
        for name, copy in self._stored().items():
            if copy.version == version and copy.created_at < oldest:
                self._drop(name)

    def _drop_least_used(self, version: str) -> None:
        copies = {n: c for n, c in self._stored().items() if c.version == version and c.modules}
        by_use = sorted(copies, key=lambda n: copies[n].last_used, reverse=True)
        for name in by_use[KEPT_PER_VERSION:]:
            self._drop(name)

    def _drop(self, name: str) -> None:
        self._runtime.remove_database_files(name)
        self._edit(lambda stored: stored.pop(name, None))

    def _stored(self) -> dict[str, ReadyCopy]:
        try:
            stored = read_json(self._runtime.state_dir() / CATALOG) or {}
        except OdooError:
            return {}
        return {name: ReadyCopy.model_validate(entry) for name, entry in stored.items()}

    def _store(self, name: str, copy: ReadyCopy) -> None:
        self._edit(lambda stored: stored.__setitem__(name, copy.model_dump()))

    def _edit(self, change) -> None:  # type: ignore[no-untyped-def]
        state = self._runtime.state_dir()
        edit_json(state / CATALOG, state / "catalog.lock", change)


def _name(spec: DatabaseSpec) -> str:
    """The same version, edition, demo data and apps always give the same name."""
    held = f"{spec.version} {spec.enterprise} {spec.demo_data} {sorted(spec.modules)}"
    return f"{PREFIX}{fnv1a(held):016x}"
