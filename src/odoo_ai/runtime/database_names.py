"""How the runtime names its PostgreSQL databases, and what a name says back.

Every database the runtime owns starts with `specs_`; only those are ever listed or
deleted. Databases made for screenshots are named after what they hold
(`specs_19_0_sale_stock_demo`), the ones people make are numbered per version
(`specs_db_19_1`, shown as "db-19-1").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from odoo_ai.runtime.version import parse_or_none

DB_PREFIX = "specs_"
MAX_NAME = 63
"""PostgreSQL's limit on database names."""

_HASH = 16


def clean_modules(modules: list[str]) -> list[str]:
    """Module names trimmed, without empty ones or duplicates, in their first order."""
    return list(dict.fromkeys(m.strip() for m in modules if m.strip()))


def demo_flags(version: str, demo_data: bool) -> list[str]:
    """odoo-bin flags that load (or skip) demo data. Odoo 19 stopped loading it by default."""
    if not demo_data:
        return ["--without-demo=all"]
    parsed = parse_or_none(version)
    return ["--with-demo"] if parsed and parsed.major >= 19 else []


@dataclass(frozen=True)
class DatabaseSpec:
    """What a database is made of: the Odoo it runs and the apps installed in it."""

    version: str
    modules: list[str] = field(default_factory=list)
    demo_data: bool = False
    enterprise: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "modules", clean_modules(self.modules))

    def name(self) -> str:
        """The same spec always gets the same name, e.g. `specs_19_0_sale_stock_demo`."""
        mods = sorted(self.modules) or ["base"]
        # Databases made before demo data really loaded on 19 had no suffix and are
        # empty, so demo databases get their own suffix and those are never reused.
        suffix = "_demo" if self.demo_data else "_nodemo"
        edition = "_ee" if self.enterprise else ""
        raw = f"{DB_PREFIX}{self.version}_{'_'.join(mods)}{edition}{suffix}"
        name = "".join(c.lower() if c.isascii() and c.isalnum() else "_" for c in raw)
        if len(name) <= MAX_NAME:
            return name
        return f"{name[: MAX_NAME - _HASH - 1]}_{fnv1a(name):016x}"


@dataclass(frozen=True)
class DbName:
    """What a `specs_*` name says about its database, for databases the catalog lacks."""

    version: str
    demo_data: bool | None
    enterprise: bool | None

    @classmethod
    def parse(cls, name: str) -> DbName:
        rest = name.removeprefix(DB_PREFIX)
        numbered = rest.startswith("db_")
        rest = rest.removeprefix("db_")
        version = _version_in(rest.split("_"), numbered)
        if numbered or is_hashed(name):
            return cls(version, None, None)
        if rest.endswith("_nodemo"):
            demo, base = False, rest.removesuffix("_nodemo")
        elif rest.endswith("_demo"):
            demo, base = True, rest.removesuffix("_demo")
        else:
            demo, base = False, rest
        return cls(version, demo, base.endswith("_ee"))


def _version_in(parts: list[str], numbered: bool) -> str:
    def digits(i: int) -> bool:
        return i < len(parts) and parts[i].isascii() and parts[i].isdigit()

    if parts[0] == "saas" and digits(1) and digits(2):
        return f"saas-{parts[1]}.{parts[2]}"
    if numbered and digits(0):
        return f"{parts[0]}.0"
    if digits(0) and digits(1):
        return f"{parts[0]}.{parts[1]}"
    return ""


def is_hashed(name: str) -> bool:
    """Whether the name was shortened with a hash, dropping its suffixes."""
    return (
        len(name) == MAX_NAME
        and name[MAX_NAME - _HASH - 1] == "_"
        and re.fullmatch(r"[0-9a-f]+", name[MAX_NAME - _HASH :]) is not None
    )


def fnv1a(text: str) -> int:
    value = 0xCBF29CE484222325
    for byte in text.encode():
        value = ((value ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return value


def number_prefix(version: str) -> str:
    """ "19.0" -> "specs_db_19_", "saas-18.2" -> "specs_db_saas_18_2_"."""
    short = version.removesuffix(".0")
    short = "".join(c if c.isascii() and c.isalnum() else "_" for c in short)
    return f"{DB_PREFIX}db_{short}_"
