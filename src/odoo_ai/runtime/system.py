"""What the app needs from the computer, in plain words for people who are not
technical: the Odoo engine and its database server, plus the programs installed
with the app. Judging (`report`, `plan`) is pure; `probe` looks at the machine.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from odoo_ai.runtime.docker_engine import Engine, EngineState
from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.models import CamelModel

Cause = Literal[
    "engineMissing",
    "engineStopped",
    "engineNoAccess",
    "postgresStopped",
    "gitMissing",
    "pdfToolsMissing",
]
FixKind = Literal["automatic", "manual"]

REINSTALL = "Reinstall Odoo AI Desktop: it comes with everything needed."
START_ENGINE_SCRIPT = (
    "if [ -d /run/systemd/system ]; then systemctl enable --now docker;"
    " else service docker start; fi"
)


@dataclass(frozen=True)
class SystemProbe:
    engine: EngineState = EngineState.READY
    postgres_running: bool = True
    git: bool = True
    pdf_tools: bool = True


class Requirement(CamelModel):
    key: str
    label: str
    ok: bool
    problem: str = ""
    cause: Cause | None = None
    help: str = ""
    fix: FixKind | None = None


class SystemReport(CamelModel):
    requirements: list[Requirement]
    ready: bool


class Fix(StrEnum):
    START_ENGINE = "startEngine"
    START_DATABASE_SERVER = "startDatabaseServer"


@dataclass(frozen=True)
class _Problem:
    cause: Cause
    text: str
    help: str
    fix: FixKind


_ENGINE_PROBLEMS = {
    EngineState.MISSING: _Problem(
        "engineMissing", "The Odoo engine is not installed.", REINSTALL, "manual"
    ),
    EngineState.STOPPED: _Problem(
        "engineStopped",
        "The Odoo engine isn't running.",
        "It runs Odoo on this computer; the app starts it.",
        "automatic",
    ),
    EngineState.NO_ACCESS: _Problem(
        "engineNoAccess",
        "The app is not allowed to use the Odoo engine yet.",
        "Log out of the computer and back in once, then check again.",
        "manual",
    ),
}
_FIXES: dict[Cause, list[Fix]] = {
    "engineStopped": [Fix.START_ENGINE, Fix.START_DATABASE_SERVER],
    "postgresStopped": [Fix.START_DATABASE_SERVER],
}


def report(probe: SystemProbe) -> SystemReport:
    requirements = [
        _requirement("engine", "Odoo engine", _ENGINE_PROBLEMS.get(probe.engine)),
        _requirement("postgresql", "Database server", _database_problem(probe)),
        _requirement(
            "git",
            "Odoo downloads",
            None
            if probe.git
            else _Problem(
                "gitMissing", "A part needed to download Odoo is missing.", REINSTALL, "manual"
            ),
        ),
        _requirement(
            "pdf",
            "PDF tools",
            None
            if probe.pdf_tools
            else _Problem(
                "pdfToolsMissing",
                "The PDF tools are not installed.",
                f"They read the reports attached in the chat. {REINSTALL}",
                "manual",
            ),
        ),
    ]
    return SystemReport(requirements=requirements, ready=all(r.ok for r in requirements))


def plan(probe: SystemProbe) -> list[Fix]:
    """What the app fixes by itself, in order; manual problems are left to the person."""
    wanted = {fix for r in report(probe).requirements if r.cause for fix in _FIXES.get(r.cause, [])}
    return [fix for fix in Fix if fix in wanted]


def probe(engine: Engine) -> SystemProbe:
    state = engine.state()
    return SystemProbe(
        engine=state,
        postgres_running=state is EngineState.READY and engine.postgres_running(),
        git=shutil.which("git") is not None,
        pdf_tools=shutil.which("pdftotext") is not None and shutil.which("pdftoppm") is not None,
    )


def run_as_root(script: str) -> str:
    """Run a shell script as root through the password window; errors are plain sentences."""
    try:
        done = subprocess.run(
            ["pkexec", "/bin/sh", "-c", script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as error:
        raise OdooError("The password window is not available on this computer.") from error
    if done.returncode in (126, 127):
        raise OdooError("The password was not given, so nothing was changed.")
    if done.returncode != 0:
        last = "\n".join((done.stdout + done.stderr).strip().splitlines()[-6:])
        raise OdooError(f"Starting the Odoo engine failed:\n{last}")
    return done.stdout


def _database_problem(probe: SystemProbe) -> _Problem | None:
    if probe.engine is not EngineState.READY or probe.postgres_running:
        return None
    return _Problem(
        "postgresStopped",
        "The database server is stopped.",
        "Odoo keeps its databases there; the app starts it.",
        "automatic",
    )


def _requirement(key: str, label: str, problem: _Problem | None) -> Requirement:
    if problem is None:
        return Requirement(key=key, label=label, ok=True)
    return Requirement(
        key=key,
        label=label,
        ok=False,
        problem=problem.text,
        cause=problem.cause,
        help=problem.help,
        fix=problem.fix,
    )
