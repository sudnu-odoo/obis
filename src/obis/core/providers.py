"""Whether each AI provider is ready (installed and logged in), and how to log in."""

import json
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class Provider(StrEnum):
    """An AI assistant the app drives. Stored in settings and in each session's
    `session.json` by its value: never change the values."""

    CLAUDE = "claude"
    ANTIGRAVITY = "antigravity"
    CODEX = "codex"

    @property
    def id(self) -> str:
        return self.value

    @property
    def display_name(self) -> str:
        return _DISPLAY_NAMES[self]


_DISPLAY_NAMES = {
    Provider.CLAUDE: "Claude",
    Provider.ANTIGRAVITY: "Antigravity",
    Provider.CODEX: "Codex",
}

ALL_PROVIDERS: tuple[Provider, ...] = tuple(Provider)
"""Every provider, in the order the model picker lists them."""


class ProviderStatus(BaseModel):
    """Readiness of one provider, shown in Settings and used to lock its models."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    provider: Provider
    name: str
    installed: bool
    logged_in: bool
    program: Path | None = Field(default=None, exclude=True)

    def ready(self) -> bool:
        return self.installed and self.logged_in


def status(provider: Provider, program: Path | None, logged_in: bool) -> ProviderStatus:
    return ProviderStatus(
        provider=provider,
        name=provider.display_name,
        installed=program is not None,
        logged_in=logged_in,
        program=program,
    )


TERMINALS = (
    "gnome-terminal",
    "ptyxis",
    "kgx",
    "konsole",
    "xfce4-terminal",
    "x-terminal-emulator",
    "xterm",
)
"""Terminals we can open a login in, in order of preference."""


def claude_logged_in(status_json: str) -> bool:
    try:
        answer = json.loads(status_json)
    except ValueError:
        return False
    return isinstance(answer, dict) and answer.get("loggedIn") is True


def login_command(provider: Provider, program: Path) -> list[str]:
    """Antigravity has no login subcommand: its first interactive run asks to sign in."""
    if provider is Provider.CLAUDE:
        return [str(program), "auth", "login"]
    if provider is Provider.CODEX:
        return [str(program), "login"]
    return [str(program)]


_STAY_OPEN = "\"$@\"; echo; printf 'Done. You can close this window and go back to Obis.'; read _"


def terminal_args(terminal: Path, command: list[str]) -> list[str]:
    """Arguments making `terminal` run `command` in a window that stays open afterwards.
    The command goes to `sh` as separate arguments, never spliced into the script,
    so paths need no quoting."""
    flag = {"gnome-terminal": "--", "ptyxis": "--", "kgx": "--", "xfce4-terminal": "-x"}.get(
        terminal.name, "-e"
    )
    return [flag, "sh", "-c", _STAY_OPEN, "sh", *command]
