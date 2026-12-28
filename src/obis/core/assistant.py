"""What every assistant gets, whichever CLI answers: the app's configuration, one turn's
inputs, the assistant's core instructions and the diagram tools server. Each provider
module turns these into a command line, following the `ProviderAdapter` contract."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Protocol

from obis.core.events import ChatEvent, Finished
from obis.core.models import Effort, Model
from obis.core.providers import Provider

SYSTEM_PROMPT: str = (resources.files("obis.core") / "assistant_core.md").read_text("utf-8")
"""Who the assistant is and how it works, given to every provider. How to do each kind of
work is in the guides (see `guides.py`), read only when a request needs one."""

MCP_SERVER_NAME = "specs"
"""Our MCP server's name; its tools appear to Claude as `mcp__specs__<tool>`."""


@dataclass
class AssistantConfig:
    """How to run the AI assistant on this machine, whichever provider answers."""

    program: Path
    provider: Provider
    read_dirs: list[Path] = field(default_factory=list)
    """Read-only folders for the assistant, e.g. the Odoo source checkouts."""
    model: str | None = None
    effort: Effort | None = None
    diagram_tools: Path | None = None
    """The program serving the diagram tools (`obis-mcp`), when found."""
    runtime_dir: Path | None = None
    """Local Odoo runtime folder, for screenshots of a fresh local Odoo."""
    demo_data: bool = True
    default_version: str = "20.0"
    sandboxed: bool = True
    """Off only where a stand-in program replaces the assistant, as in tests."""


@dataclass(frozen=True)
class DiagramTools:
    """The diagram tools server started by the assistant for one session folder."""

    program: Path
    session_dir: Path
    runtime_dir: Path | None = None
    demo_data: bool = True
    command: list[str] | None = None
    """How the CLI reaches a server already running elsewhere, instead of starting it."""


@dataclass
class TurnSpec:
    """Everything needed to run one turn of a session. Each adapter documents the
    fields it cannot honour."""

    prompt: str
    session_id: str
    resume: bool
    """False for the first turn of the conversation, true afterwards."""
    conversation_id: str | None = None
    """The CLI's own id of the conversation, for CLIs that choose it themselves."""
    program: Path | None = None
    read_dirs: list[Path] = field(default_factory=list)
    write_files: list[Path] = field(default_factory=list)
    """Files the assistant may change (the project memory), and nothing else."""
    model: str | None = None
    effort: Effort | None = None
    diagram_tools: DiagramTools | None = None


LineParser = Callable[[str], list[ChatEvent]]


@dataclass(frozen=True)
class CliInvocation:
    """How to start a provider's CLI for one turn."""

    args: list[str]
    stdin: str
    parse: LineParser
    env: dict[str, str] | None = None


class ProviderAdapter(Protocol):
    """What the app needs from one AI provider's CLI. Adding a provider means adding
    one module implementing this and listing it in `obis.core.adapters`."""

    provider: Provider
    executable: str
    """The CLI's file name, looked up on this computer."""

    def invocation(self, spec: TurnSpec, session_dir: Path) -> CliInvocation:
        """The command line of one turn; may write the CLI's config into the session.
        Raises ValueError with a message for the person when the turn cannot run."""
        ...

    def is_logged_in(self, program: Path) -> bool: ...

    def login_command(self, program: Path) -> list[str]: ...

    def list_models(self, program: Path) -> list[Model] | None:
        """What the installed CLI offers, None to use the app's own list."""
        ...


def mcp_config(tools: DiagramTools) -> dict[str, Any]:
    """The `mcpServers` configuration starting our diagram tools, as every CLI reads it."""
    if tools.command is not None:
        program, *rest = tools.command
        return {"mcpServers": {MCP_SERVER_NAME: {"command": program, "args": rest}}}
    args = ["--session-dir", str(tools.session_dir)]
    if tools.runtime_dir is not None:
        args += ["--runtime-dir", str(tools.runtime_dir)]
    if not tools.demo_data:
        args.append("--no-demo-data")
    return {"mcpServers": {MCP_SERVER_NAME: {"command": str(tools.program), "args": args}}}


def compact_json(value: Any) -> str:
    """JSON as the Rust app wrote it: no spaces, so CLI arguments stay identical."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def finished(is_error: bool, message: str | None) -> Finished:
    """The end of a turn as a CLI reported it; a failure without a message gets one."""
    if not is_error:
        return Finished(is_error=False, message=None)
    return Finished(is_error=True, message=message or "Something went wrong.")
