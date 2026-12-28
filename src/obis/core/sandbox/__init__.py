"""Keeps an assistant inside the folders its turn needs.

Claude Code only, so far: the other assistants run as before."""

import contextlib
import dataclasses
import os
import re
import shutil
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from obis import paths
from obis.core.assistant import AssistantConfig, TurnSpec, mcp_config
from obis.core.providers import Provider
from obis.core.runner import CliTurn
from obis.core.sandbox import bridge, bwrap, gateway, relay, sign_in

SYSTEM_PYTHON = "/usr/bin/python3"
BRIDGE = Path(bridge.__file__).resolve()
AI_DOMAINS = ("anthropic.com", "claude.com", "claude.ai")


class SandboxError(ValueError):
    """The assistant cannot be kept in its sandbox, so it must not run."""


@dataclass
class Sandbox:
    spec: TurnSpec
    """The turn as the assistant must be told about it, from inside the sandbox."""
    _access: bwrap.Access | None = None
    _network: Path | None = None
    """The socket that is the sandbox's only way to the network."""

    def wrap(self, turn: CliTurn) -> CliTurn:
        if self._access is None:
            return turn
        launcher = shutil.which("bwrap")
        if launcher is None:
            raise SandboxError(
                "Obis cannot protect your computer on this installation, so the assistant "
                "was not started. Reinstall Obis or ask your IT team."
            )
        program = turn.program.resolve()
        self._access.read += _installation(program)
        inside = [SYSTEM_PYTHON, "-I", str(BRIDGE), "net", str(self._network)]
        line = bwrap.command(Path(launcher), self._access, [*inside, str(program), *turn.args])
        env = bwrap.environment(dict(turn.env or os.environ))
        env["CLAUDE_CONFIG_DIR"] = str(paths.claude_config_dir())
        return dataclasses.replace(turn, program=Path(line[0]), args=line[1:], env=env)


@contextlib.contextmanager
def around(assistant: AssistantConfig, spec: TurnSpec, session_dir: Path) -> Iterator[Sandbox]:
    if assistant.provider is not Provider.CLAUDE or not assistant.sandboxed:
        yield Sandbox(spec)
        return
    with tempfile.TemporaryDirectory(prefix="obis-") as temporary:
        run = Path(temporary)
        access = bwrap.Access(cwd=session_dir, read=[session_dir, *spec.read_dirs])
        access.write += spec.write_files
        for path in [session_dir, *spec.read_dirs, *spec.write_files]:
            _refuse_secrets(path)
        # A file must exist to be shown inside; a new project has no memory yet.
        for file in spec.write_files:
            file.touch()
        access.read.append(BRIDGE)
        access.mounted += [(run, run), *_claude_state(run, session_dir)]
        network = run / "net.sock"
        credentials = paths.claude_config_dir() / ".credentials.json"
        lent = sign_in.lent(credentials, run / "claude" / ".credentials.json")
        with lent, gateway.serving(network, AI_DOMAINS):
            if spec.diagram_tools is None:
                yield Sandbox(spec, access, network)
                return
            link = run / "tools.sock"
            server = mcp_config(spec.diagram_tools)["mcpServers"]
            ((_, outside),) = server.items()
            inside = dataclasses.replace(
                spec.diagram_tools,
                command=[SYSTEM_PYTHON, "-I", str(BRIDGE), "tools", str(link)],
            )
            with relay.serving([outside["command"], *outside["args"]], link):
                told = dataclasses.replace(spec, diagram_tools=inside)
                yield Sandbox(told, access, network)


def _claude_state(run: Path, session_dir: Path) -> list[tuple[Path, Path]]:
    """A Claude folder for this turn alone, holding the sign-in and this session's own
    history. The rest of `~/.claude` stays out: other conversations, and settings whose
    commands would later run outside any sandbox."""
    real = paths.claude_config_dir()
    private = run / "claude"
    private.mkdir(mode=0o700)
    mounted = [(private, real)]
    account = paths.claude_account_file()
    if account.is_file():
        shutil.copy(account, private / ".claude.json")
    history = Path("projects") / re.sub(r"[^a-zA-Z0-9]", "-", str(session_dir.resolve()))
    (real / history).mkdir(parents=True, exist_ok=True)
    mounted.append((real / history, real / history))
    return mounted


def _installation(program: Path) -> list[Path]:
    """What the CLI needs to start: its own file, or for an npm install the whole
    Node version holding it."""
    if "node_modules" in program.parts:
        return [Path(*program.parts[: program.parts.index("node_modules")]).parent]
    return [program]


def _refuse_secrets(path: Path) -> None:
    """A linked folder such as the home folder would hand over every key."""
    granted = path.resolve()
    for secret in paths.secret_dirs():
        if secret.is_relative_to(granted) or granted.is_relative_to(secret):
            raise SandboxError(
                f"The assistant may not open {path}: it holds passwords or keys. "
                "Remove it from the project and try again."
            )
