"""One question to Claude Code outside any session, answered as plain text."""

import subprocess
from pathlib import Path

_TIMEOUT = 180


class OneShotError(Exception):
    """The CLI cannot be run, fails, or takes longer than three minutes."""


def ask(program: Path, prompt: str) -> str:
    """Ask `prompt` and return the answer. No tools, no MCP servers: it only writes text."""
    command = [str(program), "-p", "--output-format", "text", "--strict-mcp-config", "--tools", ""]
    try:
        done = subprocess.run(
            command, input=prompt, capture_output=True, text=True, timeout=_TIMEOUT, check=False
        )
    except subprocess.TimeoutExpired as e:
        raise OneShotError("Claude Code took too long to answer") from e
    except OSError as e:
        raise OneShotError(f"running Claude Code: {e}") from e
    if done.returncode != 0:
        raise OneShotError(f"Claude Code could not answer: {done.stderr.strip()}")
    return done.stdout
