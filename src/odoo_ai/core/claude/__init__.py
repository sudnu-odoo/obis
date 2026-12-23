"""Claude Code adapter: runs `claude -p` headless and reads its stream-json output."""

import subprocess
from pathlib import Path

from odoo_ai.core.assistant import CliInvocation, TurnSpec
from odoo_ai.core.claude import catalog
from odoo_ai.core.claude.command import ALLOWED_TOOLS, args
from odoo_ai.core.claude.parse import parse_line
from odoo_ai.core.models import Model
from odoo_ai.core.providers import Provider, claude_logged_in, login_command

__all__ = ["ALLOWED_TOOLS", "ClaudeAdapter", "args", "parse_line"]

LOGIN_CHECK = 10


class ClaudeAdapter:
    provider = Provider.CLAUDE
    executable = "claude"

    def invocation(self, spec: TurnSpec, session_dir: Path) -> CliInvocation:
        return CliInvocation(args=args(spec), stdin=spec.prompt, parse=parse_line)

    def is_logged_in(self, program: Path) -> bool:
        try:
            done = subprocess.run(
                [str(program), "auth", "status", "--json"],
                check=False,
                capture_output=True,
                text=True,
                timeout=LOGIN_CHECK,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return done.returncode == 0 and claude_logged_in(done.stdout)

    def login_command(self, program: Path) -> list[str]:
        return login_command(self.provider, program)

    def list_models(self, program: Path) -> list[Model] | None:
        try:
            return catalog.list_models(program)
        except catalog.CatalogError:
            return None
