"""One chat turn end to end: record the user message, run the AI CLI in the session
folder, stream events, and persist the reply."""

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from obis.core import errors, guides, project_context, sandbox, skills
from obis.core.adapters import adapter
from obis.core.assistant import AssistantConfig, DiagramTools, LineParser, TurnSpec
from obis.core.events import ChatEvent, ContextSize, Conversation, Finished, Usage, Warning
from obis.core.providers import Provider
from obis.core.runner import CliTurn, run_turn
from obis.core.transcript import Assistant, Error, TranscriptEntry, TurnRecorder, User
from obis.core.workspace import ContextUse, Hosting, Mode, SessionMeta, Workspace
from obis.runtime.version import parse_or_none

COMPACT = "/compact"
"""Shortens the conversation so far, keeping a summary (Claude's own command)."""

HANDOVER_LIMIT = 20_000
"""The longest handover, in characters; older messages are left out first."""

_HOSTING_NAMES: dict[Hosting, str] = {"sh": "Odoo.sh", "online": "Odoo Online"}

_MODE_LINES: dict[Mode, str] = {
    "auto": "[Mode: Auto. Choose Balanced or Deeper for this message, by the rules in "
    '"How far to check".]',
    "balanced": "[Mode: Balanced. The person chose it: use Deeper only when the message asks to "
    "check deeper.]",
    "deeper": "[Mode: Deeper. The person chose it for every question on how Odoo works.]",
}

_TRAILING_PUNCTUATION = re.compile(r"[^A-Za-z0-9]+$")


@dataclass(frozen=True)
class Prompt:
    """The message as the AI gets it: one line on the client's hosting and Odoo version,
    the project's context when there is one, then the text as typed. Both go with
    every message, so a change reaches the AI at once."""

    text: str
    hosting: Hosting | None = None
    version: str | None = None
    project: str | None = None
    handover: str | None = None
    """What was said in the session while this AI was away."""
    skills: str | None = None
    """The skills the message asks for with `/id`."""
    mode: Mode = "auto"

    def render(self) -> str:
        head = [self._hosting(), _MODE_LINES[self.mode]]
        head += [line for line in (_compare_line(self.text), self.handover, self.skills) if line]
        head_text = "\n".join(head)
        if self.project is not None:
            return f"{head_text}\n{self.project}\n\n{self.text}"
        return f"{head_text}\n\n{self.text}"

    def _hosting(self) -> str:
        """A version named in the message goes before the one the session is about: one
        session can hold questions on several."""
        match mentioned_versions(self.text):
            case []:
                return _hosting_line(self.hosting, self.version)
            case [(version, hosting)]:
                return _hosting_line(hosting, version)
            case _:
                return "[Hosting: this message is about several versions, named below.]"


def _hosting_line(hosting: Hosting | None, version: str | None) -> str:
    odoo = f", Odoo {version}" if version else ""
    if hosting == "online":
        return (
            f"[Hosting: Odoo Online (SaaS){odoo}. No custom Python code; check what is "
            "possible first.]"
        )
    if hosting == "sh":
        return f"[Hosting: Odoo.sh{odoo}. Custom modules with Python are possible.]"
    return (
        f"[Hosting: not chosen yet{odoo}. Ask whether the client is on Odoo Online or Odoo.sh "
        "only if the answer depends on it.]"
    )


def mentioned_versions(text: str) -> list[tuple[str, Hosting]]:
    """The Odoo versions a message names with `/version-sh-19.0` or `/version-saas-19.3`
    tokens, as (branch, hosting) in order, once each."""
    found: list[tuple[str, Hosting]] = []
    for word in text.split():
        token = _TRAILING_PUNCTUATION.sub("", word)
        if not token.startswith("/version-"):
            continue
        rest = token.removeprefix("/version-")
        hosting: Hosting
        if rest.startswith("sh-"):
            hosting, number = "sh", rest.removeprefix("sh-")
        elif rest.startswith("saas-"):
            hosting, number = "online", rest.removeprefix("saas-")
        else:
            continue
        branch = f"saas-{number}" if hosting == "online" and not number.endswith(".0") else number
        if parse_or_none(branch) and (branch, hosting) not in found:
            found.append((branch, hosting))
    return found


def named_version(workspace: Workspace, session_id: str) -> str | None:
    """The one Odoo version the person named in the session's messages with a
    `/version-…` token; `None` when they named none, or several to choose from."""
    typed = [e.text for e in workspace.read_transcript(session_id) if isinstance(e, User)]
    named = {branch for text in typed for branch, _ in mentioned_versions(text)}
    return named.pop() if len(named) == 1 else None


def _compare_line(text: str) -> str | None:
    versions = mentioned_versions(text)
    if not versions:
        return None
    named = " and ".join(f"{branch} ({_HOSTING_NAMES[hosting]})" for branch, hosting in versions)
    return (
        f"[Odoo source to use: {named}. Read it by passing them as `versions` to odoo_look_up, "
        "or two of them to odoo_compare; reading it needs no database.]"
    )


def _handover_text(entries: list[TranscriptEntry]) -> str | None:
    """The messages another AI had in the session, for the AI taking over."""
    lines = [
        f"User: {e.text}" if isinstance(e, User) else f"Other AI: {e.text}"
        for e in entries
        if isinstance(e, User | Assistant)
    ]
    if not lines:
        return None
    total = sum(len(line.encode()) + 1 for line in lines)
    while total > HANDOVER_LIMIT and len(lines) > 1:
        total -= len(lines.pop(0).encode()) + 1
    joined = "\n".join(lines)
    return (
        "[Handover: before this message the user worked in this session with another AI. "
        f"You have not seen this part; read it and continue from it.]\n{joined}\n[End of handover]"
    )


def send_message(
    workspace: Workspace,
    session_id: str,
    text: str,
    assistant: AssistantConfig,
    *,
    on_event: Callable[[ChatEvent], None],
    cancel: threading.Event,
) -> Finished:
    """Send `text` in a session and stream the reply to `on_event`. Blocks until done.

    The closing `Finished` is returned rather than streamed: it is only produced once
    the transcript and session state are saved, so the caller can release the session
    before telling the UI the turn is over. Raises only for workspace problems; AI
    failures come back as a failed `Finished` and are saved in the transcript."""
    context = _prepare_context(workspace, session_id, text, assistant)
    for message in context.warnings:
        on_event(Warning(message=message))
    try:
        spec = _turn_spec(workspace, context, text, assistant)
        with sandbox.around(assistant, spec, context.cwd) as box:
            turn, parse = _build_invocation(box, context.cwd, assistant)
            return _run_and_record(
                workspace, context.meta, turn, parse, on_event=on_event, cancel=cancel
            )
    except ValueError as e:
        # Kept in the transcript like any failed answer: the message is there already.
        workspace.append_transcript(session_id, [Error(message=str(e))])
        return Finished(is_error=True, message=str(e))


@dataclass
class _TurnContext:
    meta: SessionMeta
    cwd: Path
    project: str
    project_prompt: str | None
    handover: str | None
    warnings: list[str]


def _prepare_context(
    workspace: Workspace, session_id: str, text: str, assistant: AssistantConfig
) -> _TurnContext:
    """Record the user message, give a new session its assistant and bring the project
    context up to date."""
    meta, handover = _take_over(workspace, workspace.session(session_id), assistant.provider)
    # A version token says where the client's Odoo runs: the session remembers it.
    versions = mentioned_versions(text)
    if versions and meta.hosting != versions[0][1]:
        meta = workspace.set_hosting(session_id, versions[0][1])
    cwd = workspace.session_dir(session_id)
    # Where the session is now, not where the caller last saw it: the project decides
    # which context and memory the AI may read and write.
    project = workspace.project_of(session_id)
    guides.install(cwd)
    skills.install(workspace, cwd)
    workspace.append_transcript(session_id, [User(text=text)])
    warnings: list[str] = []
    try:
        project_prompt = project_context.prompt(workspace, project)
    except Exception as e:
        project_prompt = None
        warnings.append(
            "The project's instructions and files could not be read, so this message goes "
            f"without them: {e}"
        )
    if warnings:
        workspace.append_transcript(session_id, [Error(message=m) for m in warnings])
    return _TurnContext(meta, cwd, project, project_prompt, handover, warnings)


def _take_over(
    workspace: Workspace, meta: SessionMeta, provider: Provider
) -> tuple[SessionMeta, str | None]:
    """Give the session to `provider`; another AI taking over is told what was said
    while it was away."""
    if meta.provider == provider:
        return meta, None
    if not meta.started:
        return workspace.set_provider(meta.id, provider), None
    entries = workspace.read_transcript(meta.id)
    switched, since = workspace.switch_provider(meta.id, provider, len(entries))
    return switched, _handover_text(entries[min(since, len(entries)) :])


def _turn_spec(
    workspace: Workspace, context: _TurnContext, text: str, assistant: AssistantConfig
) -> TurnSpec:
    meta = context.meta
    spec = TurnSpec(
        prompt=_prompt(workspace, context, text),
        session_id=meta.id,
        resume=meta.started,
        conversation_id=meta.conversation_id,
        program=assistant.program,
        read_dirs=list(assistant.read_dirs),
        model=assistant.model,
        effort=assistant.effort,
        diagram_tools=_diagram_tools(assistant, context.cwd),
    )
    # Access to the project's folder and memory goes with its context, never with what
    # the message happens to say.
    if context.project_prompt is not None:
        _grant_project(workspace, context.project, spec)
    return spec


def _build_invocation(
    box: sandbox.Sandbox, cwd: Path, assistant: AssistantConfig
) -> tuple[CliTurn, LineParser]:
    invocation = adapter(assistant.provider).invocation(box.spec, cwd)
    turn = CliTurn(assistant.program, invocation.args, cwd, invocation.stdin, invocation.env)
    return box.wrap(turn), invocation.parse


def _prompt(workspace: Workspace, context: _TurnContext, text: str) -> str:
    # The CLI's own command to shorten the conversation goes as typed.
    if text.strip() == COMPACT:
        return COMPACT
    meta = context.meta
    return Prompt(
        text=text,
        skills=skills.requested(workspace, text),
        hosting=meta.hosting,
        version=meta.version,
        project=context.project_prompt,
        mode=meta.mode,
        handover=context.handover,
    ).render()


def _diagram_tools(assistant: AssistantConfig, session_dir: Path) -> DiagramTools | None:
    if assistant.diagram_tools is None:
        return None
    return DiagramTools(
        program=assistant.diagram_tools,
        session_dir=session_dir,
        runtime_dir=assistant.runtime_dir,
        demo_data=assistant.demo_data,
    )


def _grant_project(workspace: Workspace, project: str, spec: TurnSpec) -> None:
    spec.read_dirs.append(project_context.create_dir(workspace, project))
    spec.write_files.append(project_context.memory_file(workspace, project))
    # The client's linked modules are read where they are.
    folders = project_context.read(workspace, project).module_folders
    spec.read_dirs.extend(Path(folder.path) for folder in folders)


def _run_and_record(
    workspace: Workspace,
    meta: SessionMeta,
    turn: CliTurn,
    parse: LineParser,
    *,
    on_event: Callable[[ChatEvent], None],
    cancel: threading.Event,
) -> Finished:
    recorder = TurnRecorder()
    before = meta.context or ContextUse(tokens=0)
    state = _TurnState(context=before.model_copy())

    def handle(event: ChatEvent) -> None:
        if isinstance(event, Finished) and event.is_error and event.message:
            event = Finished(is_error=True, message=errors.friendly(event.message))
        # The conversation exists once the CLI produced anything, or finished cleanly.
        state.conversation_exists |= not (isinstance(event, Finished) and event.is_error)
        recorder.push(event)
        if isinstance(event, Conversation):
            state.conversation_id = event.id
        if isinstance(event, ContextSize):
            state.context.tokens = event.tokens
        if isinstance(event, Usage) and event.context_window:
            state.context.window = event.context_window
        if isinstance(event, Finished):
            state.finished = event
        else:
            on_event(event)

    run_turn(turn, parse, handle, cancel)
    workspace.append_transcript(meta.id, recorder.finish())
    if state.conversation_id is not None:
        workspace.set_conversation_id(meta.id, state.conversation_id)
    if state.context != before:
        workspace.set_context(meta.id, state.context)
    if state.conversation_exists and not meta.started:
        workspace.mark_started(meta.id)
    # run_turn guarantees a Finished; the fallback only guards a broken invariant.
    return state.finished or Finished(is_error=True, message="No answer.")


@dataclass
class _TurnState:
    context: ContextUse
    conversation_exists: bool = False
    conversation_id: str | None = None
    finished: Finished | None = None
