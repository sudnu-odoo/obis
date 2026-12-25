"""End to end against the real, logged-in CLIs on this machine. Uses real quota, so it
only runs with `-m live`."""

import json
import shutil
import sys
import threading
from pathlib import Path

import pytest

from obis.core import skills
from obis.core.adapters import adapter
from obis.core.assistant import AssistantConfig
from obis.core.assistants import Assistants
from obis.core.chat import send_message
from obis.core.claude import catalog, one_shot
from obis.core.events import ChatEvent, Finished, PlanUsage
from obis.core.locate import locate
from obis.core.providers import Provider
from obis.core.settings import SettingsStore
from obis.core.transcript import Assistant
from obis.core.workspace import Workspace

pytestmark = pytest.mark.live

OK = Finished(is_error=False, message=None)


def real(provider: Provider, model: str | None = None) -> AssistantConfig:
    program = locate("claude" if provider is Provider.CLAUDE else "agy")
    assert program is not None, f"{provider.display_name} is not installed"
    return AssistantConfig(program=program, provider=provider, model=model)


def mcp_program() -> Path:
    found = Path(sys.executable).parent / "obis-mcp"
    if not found.is_file():
        found = Path(shutil.which("obis-mcp") or "")
    assert found.is_file(), "install the app first: pip install -e ."
    return found


def new_session(tmp_path: Path, provider: Provider) -> tuple[Workspace, str]:
    ws = Workspace(tmp_path)
    ws.create_project("P")
    return ws, ws.create_session("P", "live", provider.value).id


def turn(ws: Workspace, id: str, config: AssistantConfig, text: str, events=None) -> ChatEvent:
    sink = events.append if events is not None else (lambda _: None)
    return send_message(ws, id, text, config, on_event=sink, cancel=threading.Event())


@pytest.mark.parametrize(
    ("provider", "model"), [(Provider.CLAUDE, None), (Provider.ANTIGRAVITY, "gemini-3.8-flash-low")]
)
def test_real_assistant_answers_and_resumes(tmp_path, provider, model):
    ws, id = new_session(tmp_path, provider)
    config = real(provider, model)
    if provider is Provider.ANTIGRAVITY:
        listed = adapter(provider).list_models(config.program)
        assert listed, "the installed assistant did not list its models"
        config.model = next((m.id for m in reversed(listed) if m.effort == "low"), listed[0].id)
    assert turn(ws, id, config, "Remember the word 'tangerine'. Reply with exactly: ok") == OK
    assert ws.session(id).started
    assert turn(ws, id, config, "Which word did I ask you to remember? One word.") == OK
    last = ws.read_transcript(id)[-1]
    assert isinstance(last, Assistant)
    assert "tangerine" in last.text.lower(), f"resume lost context: {last.text}"


@pytest.mark.parametrize(
    ("provider", "model"),
    [(Provider.CLAUDE, None), (Provider.ANTIGRAVITY, "gemini-3.8-flash-medium")],
)
def test_real_assistant_draws_with_the_diagram_tools(tmp_path, provider, model):
    ws, id = new_session(tmp_path, provider)
    config = real(provider, model)
    config.diagram_tools = mcp_program()
    done = turn(
        ws,
        id,
        config,
        "Using the diagram tools, add a blue box 'Sales order', a green box 'Delivery', "
        "and an arrow from the first to the second labelled 'plans'. Then reply: done",
    )
    assert done == OK
    live = [e for e in json.loads(ws.read_scene(id))["elements"] if not e.get("isDeleted")]
    kinds = [e["type"] for e in live]
    assert (kinds.count("rectangle"), kinds.count("arrow")) == (2, 1)
    texts = [e.get("text") for e in live]
    for expected in ["Sales order", "Delivery", "plans"]:
        assert expected in texts


def test_real_claude_reports_plan_usage_to_the_ui(tmp_path):
    ws, id = new_session(tmp_path, Provider.CLAUDE)
    events: list[ChatEvent] = []
    turn(ws, id, real(Provider.CLAUDE), "Reply with exactly: ok", events)
    assert any(isinstance(e, PlanUsage) and e.five_hour for e in events), events


def test_the_installed_claude_code_lists_its_models():
    labels = [m.label for m in catalog.list_models(real(Provider.CLAUDE).program)]
    assert any(label.startswith("Opus ") for label in labels), labels


def test_claude_code_writes_a_skill_from_a_description():
    answer = one_shot.ask(
        real(Provider.CLAUDE).program,
        skills.writing_prompt(
            "Check that customer returns go back to the warehouse they were shipped from."
        ),
    )
    assert skills.parse_written(answer).description


def test_real_provider_status_reports_both_assistants(tmp_path):
    statuses = Assistants(SettingsStore(tmp_path / "settings.json"), None).statuses()
    assert len(statuses) == 2
    # On the developer machine both are installed and logged in.
    assert all(s.ready() for s in statuses), statuses
