"""The plain-text report of the setup to paste to whoever helps, with the person's
home folder and user name hidden."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from odoo_ai.runtime.sources import BrokenSource, VersionInfo
from odoo_ai.runtime.system import SystemReport


@dataclass(frozen=True)
class AssistantLine:
    name: str
    installed: bool
    logged_in: bool


@dataclass(frozen=True)
class SupportReport:
    app_version: str
    system: SystemReport
    versions: list[VersionInfo]
    broken: list[BrokenSource]
    assistants: list[AssistantLine]
    failed_steps: list[tuple[str, str]]
    """Setup steps that failed in this run of the app: (step, message)."""
    home: Path
    user: str

    def render(self) -> str:
        lines = [f"Odoo AI Desktop {self.app_version}", "", "Tools"]
        lines += [
            f"  ok    {r.label}"
            if r.cause is None
            else f"  FAIL  {r.label}: {r.problem} ({r.cause})"
            for r in self.system.requirements
        ]
        lines.append("Odoo source")
        lines += [
            f"  {v.version}  community {v.community_path or '-'}  enterprise "
            f"{v.enterprise_path or '-'}  engine {'ready' if v.python_ready else 'not ready'}"
            for v in self.versions
        ]
        lines += [f"  MISSING {b.version} {b.edition.value}: {b.path}" for b in self.broken]
        lines.append("AI assistants")
        lines += [f"  {a.name}: {_assistant_state(a)}" for a in self.assistants]
        if self.failed_steps:
            lines.append("Failed steps")
            lines += [f"  {step}: {message}" for step, message in self.failed_steps]
        return redact("\n".join(lines), self.home, self.user)


def _assistant_state(a: AssistantLine) -> str:
    if not a.installed:
        return "not installed"
    return "ready" if a.logged_in else "not logged in"


def redact(text: str, home: Path, user: str) -> str:
    """Hide the home folder (shown as ~) and the user name."""
    if len(str(home)) > 1:
        text = text.replace(str(home), "~")
    # A short name ("al") would also match inside ordinary words.
    if len(user) > 2:
        text = text.replace(f"/{user}/", "/<user>/").replace(f'"{user}"', '"<user>"')
    return text
