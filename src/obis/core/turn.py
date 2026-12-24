"""Preparing one chat turn: which assistant answers, with which model and effort, and
which Odoo source it reads. The app only gathers the inputs and runs the result."""

import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from obis.core import models
from obis.core.assistant import AssistantConfig
from obis.core.chat import mentioned_versions
from obis.core.providers import Provider, ProviderStatus
from obis.core.settings import Settings
from obis.core.workspace import SessionMeta


class OdooSources(Protocol):
    """The Odoo source folders downloaded on this computer."""

    def source_dirs(self) -> list[Path]: ...

    def source_dirs_for(self, version: str) -> list[Path]: ...


@dataclass(frozen=True)
class TurnRequest:
    """What the person sent, and the session it goes to."""

    session: SessionMeta
    text: str
    model: str | None = None
    """The model chosen in the composer for this message."""
    effort: str | None = None


class TurnError(Exception):
    """Why a turn cannot run, as a message for the person."""


class AssistantNotReadyError(TurnError):
    """The assistant is missing or logged out: worth checking the computer again, the
    person may have just installed it or logged in."""


class RefusedError(TurnError):
    """The message or the choice of assistant is not acceptable as it is."""


def prepare_turn(
    base: AssistantConfig,
    settings: Settings,
    assistants: list[ProviderStatus],
    request: TurnRequest,
    sources: OdooSources | None = None,
) -> AssistantConfig:
    """How a turn runs, from the app's base config, the latest settings and the
    assistants on this computer. A new session is given the returned provider when the
    turn starts (see `chat.send_message`)."""
    if not request.text.strip():
        raise RefusedError("The message is empty.")
    session = request.session
    chosen = models.provider_of(request.model) if request.model else None
    provider = models.session_provider(
        Provider(session.provider), session.started, chosen, Provider(settings.provider)
    )
    program = _ready_program(assistants, provider)
    effort = models.Effort.parse_lenient(request.effort) if request.effort else None
    model = request.model if request.model and models.is_valid(provider, request.model) else None
    read_dirs = base.read_dirs
    if sources is not None:
        asked = [version for version, _ in mentioned_versions(request.text)]
        read_dirs = _source_dirs(sources, session.version, asked)
    return dataclasses.replace(
        base,
        provider=provider,
        program=program,
        demo_data=settings.demo_data,
        effort=effort,
        model=model,
        read_dirs=read_dirs,
    )


def _ready_program(assistants: list[ProviderStatus], provider: Provider) -> Path:
    status = next((s for s in assistants if s.provider == provider), None)
    if status is None:
        raise AssistantNotReadyError("Unknown assistant.")
    if status.program is None:
        raise AssistantNotReadyError(f"{status.name} is not installed on this computer.")
    if not status.logged_in:
        raise AssistantNotReadyError(
            f"{status.name} is not logged in. Log in from the model menu or in Settings."
        )
    return status.program


def _source_dirs(sources: OdooSources, version: str | None, asked: list[str]) -> list[Path]:
    """Only the session's version when it is here, so the assistant never mixes up two
    versions' code, plus those the message asks about; otherwise every version downloaded."""
    own = sources.source_dirs_for(version) if version else []
    if not own:
        return sources.source_dirs()
    others = [path for other in asked for path in sources.source_dirs_for(other)]
    return list(dict.fromkeys(own + others))
