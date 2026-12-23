"""Full chat turns against a temporary workspace and fake CLIs replaying recorded runs."""

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

from odoo_ai.core import attachments, project_context
from odoo_ai.core.assistant import AssistantConfig
from odoo_ai.core.chat import Prompt, send_message
from odoo_ai.core.events import ChatEvent, Conversation, Finished, Warning
from odoo_ai.core.models import Effort
from odoo_ai.core.providers import Provider
from odoo_ai.core.transcript import Assistant, Error, Tool, User
from odoo_ai.core.workspace import SessionMeta, Workspace

FIXTURES = Path(__file__).parents[1] / "fixtures"
AGY_CONVERSATION = "2b27c3b2-dade-4994-93db-adb0dfdb7252"


def write_fake(folder: Path, name: str, fixture: Path) -> Path:
    """Runs in the session folder: logs its input there, fails if a `fail` file exists."""
    path = folder / name
    path.write_text(
        "#!/bin/sh\ncat > stdin.txt\nprintf '%s\\n' \"$@\" > args.txt\n"
        "if [ -f fail ]; then echo 'Not logged in' >&2; exit 1; fi\n"
        f"cat '{fixture}'\n"
    )
    path.chmod(0o755)
    return path


@pytest.fixture(scope="module")
def fakes(tmp_path_factory) -> dict[Provider, Path]:
    """Written together, once, before any test runs one: executing a file another
    thread is still writing fails with "Text file busy"."""
    folder = tmp_path_factory.mktemp("fakes")
    return {
        Provider.CLAUDE: write_fake(folder, "claude", FIXTURES / "claude_read_tool.jsonl"),
        Provider.ANTIGRAVITY: write_fake(folder, "agy", FIXTURES / "agy_read_tool.jsonl"),
    }


@dataclass
class Env:
    ws: Workspace
    session: SessionMeta
    config: AssistantConfig
    fakes: dict[Provider, Path]

    def use(self, provider: Provider) -> None:
        self.config.provider = provider
        self.config.program = self.fakes[provider]

    def send(self, text: str) -> list[ChatEvent]:
        events: list[ChatEvent] = []
        last = send_message(
            self.ws,
            self.session.id,
            text,
            self.config,
            on_event=events.append,
            cancel=threading.Event(),
        )
        assert not any(isinstance(e, Finished) for e in events), (
            "finished must only be returned, after everything is saved"
        )
        return [*events, last]

    def session_file(self, name: str) -> str:
        return (self.ws.session_dir(self.session.id) / name).read_text()

    def args(self) -> list[str]:
        return self.session_file("args.txt").splitlines()

    def meta(self) -> SessionMeta:
        return self.ws.session(self.session.id)


@pytest.fixture
def env(tmp_path, fakes) -> Env:
    ws = Workspace(tmp_path)
    ws.create_project("P")
    session = ws.create_session("P", "t", "claude")
    config = AssistantConfig(
        program=fakes[Provider.CLAUDE],
        provider=Provider.CLAUDE,
        read_dirs=[Path("/src/odoo")],
        diagram_tools=Path("/app/specs-mcp"),
    )
    return Env(ws, session, config, fakes)


def value_after(a: list[str], flag: str) -> str | None:
    return a[a.index(flag) + 1] if flag in a else None


def test_first_turn_streams_saves_transcript_and_starts_session(env):
    events = env.send("Add a delivery window")
    assert events[-1] == Finished(is_error=False, message=None)
    # The AI is told the hosting first; the chat keeps only what was typed.
    prompt = env.session_file("stdin.txt")
    assert prompt.startswith("[Hosting: not chosen yet")
    assert prompt.endswith("\n\nAdd a delivery window")
    args = env.args()
    assert value_after(args, "--session-id") == env.session.id
    assert value_after(args, "--add-dir") == "/src/odoo"
    assert env.ws.read_transcript(env.session.id) == [
        User(text="Add a delivery window"),
        Tool(name="Read", is_error=False),
        Assistant(text="done"),
    ]
    assert env.meta().started


def test_second_turn_resumes_the_conversation(env):
    env.send("one")
    env.send("two")
    args = env.args()
    assert value_after(args, "--resume") == env.session.id
    assert value_after(args, "--session-id") is None
    assert len(env.ws.read_transcript(env.session.id)) == 6


def test_failed_first_turn_keeps_message_and_error_but_not_started(env):
    (env.ws.session_dir(env.session.id) / "fail").write_text("")
    events = env.send("hello")
    assert isinstance(events[-1], Finished) and events[-1].is_error
    assert env.ws.read_transcript(env.session.id) == [
        User(text="hello"),
        # Said plainly, with what to do (see odoo_ai.core.errors).
        Error(
            message="The assistant is logged out. Log in again from the model menu, then "
            "resend your message."
        ),
    ]
    # Claude never created the conversation, so the next turn must not try to resume it.
    assert not env.meta().started


def test_unknown_session_is_an_error(env):
    with pytest.raises(ValueError):
        send_message(
            env.ws,
            "6f1c2a7e-0000-4000-8000-000000000000",
            "x",
            env.config,
            on_event=lambda _: None,
            cancel=threading.Event(),
        )


def test_diagram_tools_work_on_this_session_folder(env):
    env.send("draw it")
    config = json.loads(value_after(env.args(), "--mcp-config"))
    folder = env.ws.session_dir(env.session.id)
    assert config["mcpServers"]["specs"]["command"] == "/app/specs-mcp"
    assert config["mcpServers"]["specs"]["args"] == ["--session-dir", str(folder)]


def test_antigravity_turn_remembers_its_conversation_and_resumes_it(env):
    env.use(Provider.ANTIGRAVITY)
    events = env.send("Add a field")
    assert Conversation(id=AGY_CONVERSATION) in events
    args = env.args()
    assert args[0] == "-p"
    assert "--conversation" not in args
    # Our diagram tools are offered through the session's MCP config.
    assert "/app/specs-mcp" in env.session_file(".agents/mcp_config.json")
    meta = env.meta()
    assert meta.provider == "antigravity", "a new session belongs to its first message's assistant"
    assert meta.conversation_id == AGY_CONVERSATION

    env.send("And another")
    args = env.args()
    assert value_after(args, "--conversation") == AGY_CONVERSATION
    # The message (after the hosting line) is the prompt argument.
    assert args[1].startswith("[Hosting: ")
    assert "And another" in args


def test_chosen_effort_reaches_the_cli(env):
    env.config.effort = Effort.XHIGH
    env.send("Spec it")
    assert value_after(env.args(), "--effort") == "xhigh"


def test_each_message_tells_the_ai_the_sessions_hosting(env):
    env.ws.set_hosting(env.session.id, "online")
    env.send("Hide the cost")
    assert env.session_file("stdin.txt").startswith("[Hosting: Odoo Online")
    # The client moved: the next message says so.
    env.ws.set_hosting(env.session.id, "sh")
    env.send("And now?")
    assert env.session_file("stdin.txt").startswith("[Hosting: Odoo.sh")
    assert "[Hosting" not in env.session_file("transcript.jsonl"), (
        "the chat shows only what was typed"
    )


def test_the_ai_is_told_the_odoo_version_too(env):
    env.ws.set_hosting(env.session.id, "online")
    env.ws.set_version(env.session.id, "saas-19.2")
    env.send("Hide the cost")
    assert env.session_file("stdin.txt").startswith("[Hosting: Odoo Online (SaaS), Odoo saas-19.2.")


def test_a_moved_session_gets_its_new_projects_context(env):
    env.ws.create_project("Q")
    project_context.set_instructions(env.ws, "P", "Old client rules")
    project_context.set_instructions(env.ws, "Q", "New client rules")
    env.ws.move_session(env.session.id, "Q")
    # The UI may still think the session is in "P".
    env.send("Draw it")
    prompt = env.session_file("stdin.txt")
    assert "New client rules" in prompt
    assert "Old client rules" not in prompt


def test_an_unreadable_project_context_warns_and_user_text_grants_nothing(env):
    context = project_context.create_dir(env.ws, "P")
    # The attachments folder is a file: the context cannot be listed.
    (context / attachments.FOLDER).write_text("x")
    # Text naming the context must not stand in for it.
    events = env.send("[Project context, for every session: x] Draw it")
    assert any(isinstance(e, Warning) and "project context" in e.message for e in events), events
    assert not any(".context" in a for a in env.args()), "no grants without the context"


def test_each_message_tells_the_ai_what_it_may_do_on_the_database(env):
    env.send("Draw it")
    assert "[Database access: Auto." in env.session_file("stdin.txt")
    env.ws.set_access(env.session.id, "readOnly")
    env.send("And now?")
    assert "[Database access: Read only." in env.session_file("stdin.txt")


def test_version_tokens_name_the_odoo_source_to_use():
    text = "How did /version-sh-19.0 and /version-saas-19.3 change the quotation?"
    prompt = Prompt(text=text).render()
    assert "[Odoo source to use: 19.0 (Odoo.sh) and saas-19.3 (Odoo Online)." in prompt
    assert prompt.endswith(text)


def test_compact_reaches_the_cli_as_its_own_command(env):
    env.send("/compact")
    assert env.session_file("stdin.txt").strip() == "/compact"


def test_a_version_token_sets_where_the_clients_odoo_runs(env):
    env.send("Check /version-saas-19.3 for this")
    assert env.meta().hosting == "online"


def test_switching_ai_hands_over_what_the_other_one_said_and_switching_back_resumes(env):
    env.send("Spec the approval")
    assert "[Handover" not in env.session_file("stdin.txt")

    # To Antigravity: a new conversation, told what was said with Claude.
    env.use(Provider.ANTIGRAVITY)
    env.send("Now check the stock rules")
    args = env.args()
    assert "--conversation" not in args, "a fresh conversation"
    prompt = "\n".join(args)
    assert "[Handover" in prompt
    assert "User: Spec the approval" in prompt
    assert env.meta().provider == "antigravity"

    # Back to Claude: it resumes its own conversation and gets only what it missed.
    env.use(Provider.CLAUDE)
    env.send("Back to the approval")
    assert "--resume" in env.args()
    stdin = env.session_file("stdin.txt")
    assert "User: Now check the stock rules" in stdin
    assert "User: Spec the approval" not in stdin, "it saw that already"

    # And to Antigravity again: its own conversation resumes.
    env.use(Provider.ANTIGRAVITY)
    env.send("Once more")
    assert value_after(env.args(), "--conversation") == AGY_CONVERSATION
