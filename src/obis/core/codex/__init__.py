"""Codex CLI adapter. MCP writes outputs; sandboxed commands read source and edit memory."""

import subprocess
from pathlib import Path

from obis.core.assistant import CliInvocation, TurnSpec
from obis.core.codex import catalog, command
from obis.core.models import Model
from obis.core.providers import Provider, login_command


class CodexAdapter:
    provider = Provider.CODEX
    executable = "codex"

    def invocation(self, spec: TurnSpec, session_dir: Path) -> CliInvocation:
        return command.invocation(spec, session_dir)

    def is_logged_in(self, program: Path) -> bool:
        try:
            done = subprocess.run(
                [str(program), "login", "status"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return done.returncode == 0 and "logged in" in (done.stdout + done.stderr).lower()

    def login_command(self, program: Path) -> list[str]:
        return login_command(self.provider, program)

    def list_models(self, program: Path) -> list[Model] | None:
        return catalog.list_models(program)
