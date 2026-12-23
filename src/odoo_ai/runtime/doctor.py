"""The environment report of Settings: the computer as `system` judges it, the Odoo
source and the AI assistants, with a short hint for whatever is missing."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from odoo_ai.runtime.models import CamelModel
from odoo_ai.runtime.system import Requirement, SystemReport

Status = Literal["ok", "warning", "missing"]


class Check(CamelModel):
    key: str
    label: str
    status: Status
    detail: str
    hint: str | None = None
    required: bool


class Report(CamelModel):
    checks: list[Check]

    def is_ready(self) -> bool:
        return all(not c.required or c.status != "missing" for c in self.checks)


@dataclass
class Probe:
    odoo_sources: list[Path] = field(default_factory=list)
    """Downloaded Community folders (`.../sources/<version>/odoo`)."""
    assistants: list[str] = field(default_factory=list)
    """The AI assistants installed, by name."""


def check(system: SystemReport, probe: Probe) -> Report:
    checks = [_requirement(r) for r in system.requirements]
    checks += [_source(probe), _assistant(probe)]
    return Report(checks=checks)


def _requirement(r: Requirement) -> Check:
    if r.ok:
        return Check(key=r.key, label=r.label, status="ok", detail="ready", required=True)
    return Check(
        key=r.key,
        label=r.label,
        status="missing",
        detail=r.problem,
        hint=f"{r.problem} {r.help}",
        required=True,
    )


def _source(probe: Probe) -> Check:
    versions = [p.parent.name for p in probe.odoo_sources if p.name == "odoo"]
    if versions:
        return Check(
            key="odoo_source",
            label="Odoo source",
            status="ok",
            detail=", ".join(versions),
            required=False,
        )
    return Check(
        key="odoo_source",
        label="Odoo source",
        status="warning",
        detail="not downloaded yet",
        hint="Downloaded automatically in the background (a few hundred MB).",
        required=False,
    )


def _assistant(probe: Probe) -> Check:
    if probe.assistants:
        return Check(
            key="ai",
            label="AI assistant",
            status="ok",
            detail=", ".join(probe.assistants),
            required=True,
        )
    return Check(
        key="ai",
        label="AI assistant",
        status="missing",
        detail="none installed",
        hint="Install Claude Code or Antigravity and sign in. The assistant writes the specs.",
        required=True,
    )
