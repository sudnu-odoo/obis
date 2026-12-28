"""The app's assistants state, against fake CLIs found on PATH."""

import threading
from contextlib import nullcontext
from pathlib import Path

import pytest

from obis.core import sandbox
from obis.core.assistants import AssistantError, Assistants
from obis.core.events import ChatEvent, Finished
from obis.core.providers import Provider
from obis.core.settings import SettingsStore
from obis.core.turn import RefusedError, TurnRequest
from obis.core.workspace import Workspace

FIXTURE = Path(__file__).parents[1] / "fixtures" / "claude_read_tool.jsonl"

FAKE_CLAUDE = f"""#!/bin/sh
case "$1 $2" in
  "auth status") echo '{{"loggedIn": true}}'; exit 0;;
esac
cat > /dev/null
if [ -f slow ]; then sleep 30.5151; fi
cat '{FIXTURE}'
"""


@pytest.fixture
def assistants(tmp_path, monkeypatch) -> Assistants:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude = bin_dir / "claude"
    claude.write_text(FAKE_CLAUDE)
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    # The fake CLI reads its recorded answer from a folder no sandbox would show.
    monkeypatch.setattr(sandbox, "around", lambda _, spec, __: nullcontext(sandbox.Sandbox(spec)))
    return Assistants(SettingsStore(tmp_path / "settings.json"), None)


@pytest.fixture
def ws(tmp_path) -> Workspace:
    workspace = Workspace(tmp_path / "ws")
    workspace.create_project("P")
    return workspace


class Turn:
    def __init__(self) -> None:
        self.events: list[ChatEvent] = []
        self.done = threading.Event()

    def __call__(self, event: ChatEvent) -> None:
        self.events.append(event)
        if isinstance(event, Finished):
            self.done.set()


def test_only_installed_and_logged_in_assistants_are_ready(assistants):
    by_provider = {s.provider: s for s in assistants.statuses()}
    assert by_provider[Provider.CLAUDE].ready()
    assert not by_provider[Provider.ANTIGRAVITY].installed


def test_models_of_an_assistant_that_is_not_ready_are_locked(assistants):
    listed = assistants.list_models()
    assert not any(m.locked for m in listed if m.provider == "Claude")
    assert all(m.locked for m in listed if m.provider == "Antigravity")


def test_a_turn_runs_in_the_background_and_frees_the_session_before_finishing(assistants, ws):
    session = ws.create_session("P", "t", "claude")
    turn = Turn()
    seen_running: list[list[str]] = []

    def on_event(event: ChatEvent) -> None:
        if isinstance(event, Finished):
            seen_running.append(assistants.running.turns())
        turn(event)

    assistants.start_turn(ws, TurnRequest(session=session, text="hi"), on_event)
    assert turn.done.wait(10)
    assert turn.events[-1] == Finished(is_error=False, message=None)
    assert seen_running == [[]]


def test_a_session_answers_one_message_at_a_time_and_can_be_stopped(assistants, ws):
    session = ws.create_session("P", "t", "claude")
    (ws.session_dir(session.id) / "slow").write_text("")
    turn = Turn()
    assistants.start_turn(ws, TurnRequest(session=session, text="hi"), turn)
    with pytest.raises(AssistantError, match="still answering"):
        assistants.start_turn(ws, TurnRequest(session=session, text="again"), Turn())
    assert assistants.running.turns() == [session.id]
    assistants.running.cancel(session.id)
    assert turn.done.wait(10)
    assert turn.events[-1] == Finished(is_error=True, message="Stopped.")


def test_a_refused_message_leaves_the_session_free(assistants, ws):
    session = ws.create_session("P", "t", "claude")
    with pytest.raises(RefusedError):
        assistants.start_turn(ws, TurnRequest(session=session, text=" "), Turn())
    assert assistants.running.turns() == []


def test_without_a_sign_in_claude_usage_is_unavailable(assistants):
    claude, agy, codex = assistants.usage(force=True)
    assert (claude.provider, claude.available) == (Provider.CLAUDE, False)
    assert (agy.provider, agy.available) == (Provider.ANTIGRAVITY, False)
    assert (codex.provider, codex.available) == (Provider.CODEX, False)


def test_logging_in_to_a_missing_assistant_says_so(assistants):
    with pytest.raises(AssistantError, match="not installed"):
        assistants.login(Provider.ANTIGRAVITY)
