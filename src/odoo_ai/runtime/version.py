"""Odoo versions as branch names: `19.0` (stable) and `saas-18.2` (Odoo Online)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from odoo_ai.runtime.errors import OdooError

_VERSION = re.compile(r"(saas-)?(\d+)\.(\d+)")


@dataclass(frozen=True, order=True)
class OdooVersion:
    """Ordered by release: `17.0 < saas-17.2 < 18.0 < saas-18.2 < 19.0`."""

    major: int
    minor: int
    saas: bool

    @classmethod
    def parse(cls, text: str) -> OdooVersion:
        match = _VERSION.fullmatch(text)
        if match is None:
            raise OdooError(f'"{text}" is not an Odoo version (like 19.0 or saas-19.2).')
        return cls(int(match[2]), int(match[3]), match[1] is not None)

    @classmethod
    def from_module_version(cls, latest: str) -> OdooVersion | None:
        """The version a database's `base` module records: "saas~19.2.1.3" -> saas-19.2."""
        parts = latest.strip().replace("saas~", "saas-").split(".")
        if len(parts) < 2:
            return None
        try:
            return cls.parse(f"{parts[0]}.{parts[1]}")
        except OdooError:
            return None

    def is_release_branch(self) -> bool:
        """Stable branches end in `.0`; SaaS ones never do."""
        return self.saas == (self.minor > 0)

    def list_view_type(self) -> str:
        """Odoo called list views `tree` up to 17.0."""
        return "tree" if (self.major, self.minor) <= (17, 0) else "list"

    def __str__(self) -> str:
        return f"{'saas-' if self.saas else ''}{self.major}.{self.minor}"


def validate_version(version: str) -> None:
    OdooVersion.parse(version)


def parse_or_none(text: str) -> OdooVersion | None:
    try:
        return OdooVersion.parse(text)
    except OdooError:
        return None


def release_branch(branch: str) -> OdooVersion | None:
    """A branch Odoo publishes ("19.0", "saas-19.2"), for sorting newest first."""
    parsed = parse_or_none(branch)
    return parsed if parsed and parsed.is_release_branch() else None


def latest_saas(versions: list[str]) -> str | None:
    """The newest Odoo Online version among `versions`; other names are skipped."""
    saas = [(v, text) for text in versions if (v := parse_or_none(text)) and v.saas]
    return max(saas)[1] if saas else None
