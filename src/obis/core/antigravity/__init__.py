"""Antigravity CLI (`agy`) adapter: runs `agy -p` headless and reads its stream-json output."""

import subprocess
from dataclasses import replace
from pathlib import Path

from obis.core.antigravity import catalog
from obis.core.antigravity.command import PromptTooLongError, args, write_mcp_config
from obis.core.antigravity.parse import parse_line
from obis.core.assistant import CliInvocation, TurnSpec
from obis.core.models import Effort, Model
from obis.core.providers import Provider, login_command

__all__ = ["AntigravityAdapter", "PromptTooLongError", "args", "parse_line", "write_mcp_config"]

LOGIN_CHECK = 10


class AntigravityAdapter:
    provider = Provider.ANTIGRAVITY
    executable = "agy"

    def invocation(self, spec: TurnSpec, session_dir: Path) -> CliInvocation:
        if spec.model is None and spec.program is not None:
            listed = self.list_models(spec.program)
            if listed:
                model = next((m.id for m in listed if m.effort is Effort.MEDIUM), listed[0].id)
                spec = replace(spec, model=model)
        if spec.diagram_tools is not None:
            write_mcp_config(session_dir, spec.diagram_tools)
        # The prompt is an argument; nothing is read from stdin.
        return CliInvocation(args=args(spec), stdin="", parse=parse_line)

    def is_logged_in(self, program: Path) -> bool:
        # agy has no status command; listing models needs a login and fails without one.
        try:
            done = subprocess.run(
                [str(program), "models"],
                check=False,
                capture_output=True,
                timeout=LOGIN_CHECK,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return done.returncode == 0

    def login_command(self, program: Path) -> list[str]:
        return login_command(self.provider, program)

    def list_models(self, program: Path) -> list[Model] | None:
        return catalog.list_models(program)
