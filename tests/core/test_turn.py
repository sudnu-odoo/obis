from pathlib import Path

import pytest

from obis.core.assistant import AssistantConfig
from obis.core.models import Effort
from obis.core.providers import Provider, ProviderStatus, status
from obis.core.settings import Settings
from obis.core.turn import (
    AssistantNotReadyError,
    RefusedError,
    TurnRequest,
    prepare_turn,
)
from obis.core.workspace import SessionMeta


def base() -> AssistantConfig:
    return AssistantConfig(program=Path(), provider=Provider.CLAUDE, demo_data=False)


def assistant(provider: Provider, installed: bool, logged_in: bool) -> ProviderStatus:
    program = Path(f"/bin/{provider.id}") if installed else None
    return status(provider, program, logged_in)


def session(provider: str, started: bool, version: str | None = None) -> SessionMeta:
    return SessionMeta(
        id="s1",
        title="t",
        provider=provider,
        created_at=0,
        updated_at=0,
        started=started,
        version=version,
    )


def request(meta: SessionMeta, text: str, model: str | None = None) -> TurnRequest:
    return TurnRequest(session=meta, text=text, model=model, effort="high")


BOTH = [
    assistant(Provider.CLAUDE, True, True),
    assistant(Provider.ANTIGRAVITY, True, True),
]


def test_an_empty_message_is_refused():
    with pytest.raises(RefusedError, match=r"The message is empty\."):
        prepare_turn(base(), Settings(), BOTH, request(session("claude", False), "  "))


def test_a_new_session_takes_the_assistant_of_the_chosen_model():
    config = prepare_turn(
        base(), Settings(), BOTH, request(session("claude", False), "hi", "gemini-3.8-flash-medium")
    )
    assert config.provider is Provider.ANTIGRAVITY
    assert config.program == Path("/bin/antigravity")
    assert config.model == "gemini-3.8-flash-medium"


def test_a_started_session_switches_to_the_chosen_models_assistant():
    meta = session("claude", True)
    switched = prepare_turn(
        base(), Settings(), BOTH, request(meta, "hi", "gemini-3.8-flash-medium")
    )
    assert switched.provider is Provider.ANTIGRAVITY
    kept = prepare_turn(base(), Settings(), BOTH, request(meta, "hi"))
    assert kept.provider is Provider.CLAUDE


def test_an_assistant_must_be_installed_and_logged_in():
    meta = session("claude", False)
    logged_out = [assistant(Provider.CLAUDE, True, False)]
    with pytest.raises(AssistantNotReadyError, match="is not logged in"):
        prepare_turn(base(), Settings(), logged_out, request(meta, "hi"))
    missing = [assistant(Provider.CLAUDE, False, False)]
    with pytest.raises(AssistantNotReadyError, match="is not installed"):
        prepare_turn(base(), Settings(), missing, request(meta, "hi"))


def test_only_a_missing_or_logged_out_assistant_is_worth_checking_again():
    meta = session("claude", False)
    with pytest.raises(AssistantNotReadyError):
        prepare_turn(
            base(), Settings(), [assistant(Provider.CLAUDE, True, False)], request(meta, "hi")
        )
    with pytest.raises(RefusedError):
        prepare_turn(base(), Settings(), BOTH, request(meta, " "))


def test_the_latest_settings_and_a_valid_effort_apply():
    settings = Settings(demo_data=True, default_version="19.0")
    meta = session("claude", True)
    config = prepare_turn(base(), settings, BOTH, TurnRequest(meta, "hi", effort="ludicrous"))
    assert config.demo_data
    assert config.effort is None, "an unknown effort is left out"
    assert prepare_turn(base(), settings, BOTH, request(meta, "hi")).effort is Effort.HIGH


class FakeSources:
    def __init__(self, versions: list[str]) -> None:
        self.versions = versions

    def source_dirs(self) -> list[Path]:
        return [Path(f"/sources/{v}/odoo") for v in self.versions]

    def source_dirs_for(self, version: str) -> list[Path]:
        return [Path(f"/sources/{version}/odoo")] if version in self.versions else []


def test_the_assistant_reads_only_the_sessions_version_when_it_is_here():
    sources = FakeSources(["19.0", "20.0"])
    own = prepare_turn(
        base(), Settings(), BOTH, request(session("claude", True, "19.0"), "hi"), sources
    )
    assert own.read_dirs == [Path("/sources/19.0/odoo")]
    # Not chosen yet, or not downloaded: every version here.
    every = prepare_turn(base(), Settings(), BOTH, request(session("claude", True), "hi"), sources)
    assert len(every.read_dirs) == 2
    other = prepare_turn(
        base(), Settings(), BOTH, request(session("claude", True, "18.0"), "hi"), sources
    )
    assert len(other.read_dirs) == 2


def test_a_message_naming_another_version_lets_the_assistant_read_it_too():
    sources = FakeSources(["18.0", "19.0", "20.0"])
    asked = request(session("claude", True, "19.0"), "What changed in /version-sh-20.0?")
    config = prepare_turn(base(), Settings(), BOTH, asked, sources)
    assert config.read_dirs == [Path("/sources/19.0/odoo"), Path("/sources/20.0/odoo")]
