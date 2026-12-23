"""Antigravity CLI (`agy`) adapter: runs `agy -p` headless and reads its stream-json output."""

import subprocess
from pathlib import Path

from odoo_ai.core.antigravity.command import PromptTooLongError, args, write_mcp_config
from odoo_ai.core.antigravity.parse import parse_line
from odoo_ai.core.assistant import CliInvocation, TurnSpec
from odoo_ai.core.models import Model
from odoo_ai.core.providers import Provider, login_command

__all__ = ["AntigravityAdapter", "PromptTooLongError", "args", "parse_line", "write_mcp_config"]

LOGIN_CHECK = 10


class AntigravityAdapter:
    provider = Provider.ANTIGRAVITY
    executable = "agy"

    def invocation(self, spec: TurnSpec, session_dir: Path) -> CliInvocation:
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
        return None
