"""The app's AI assistants: which are ready, their models, their plan usage, and the
chat turns running now."""

import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from obis.core import chat, usage
from obis.core.adapters import adapter
from obis.core.assistant import AssistantConfig
from obis.core.codex import usage as codex_usage
from obis.core.events import ChatEvent, Finished
from obis.core.locate import locate
from obis.core.models import Model, all_models
from obis.core.providers import (
    ALL_PROVIDERS,
    TERMINALS,
    Provider,
    ProviderStatus,
    status,
    terminal_args,
)
from obis.core.running import Reservation, RunningSessions
from obis.core.settings import Settings, SettingsStore
from obis.core.turn import AssistantNotReadyError, OdooSources, TurnRequest, prepare_turn
from obis.core.usage import ProviderUsage, UsageCache, UsageError
from obis.core.workspace import Workspace

STATUS_FRESH = 60.0
"""Seconds a check of the assistants stays good: checking runs their CLIs (over a
second with agy), too slow to repeat for every message."""

MCP_PROGRAM = "obis-mcp"


class OdooRuntime(OdooSources, Protocol):
    @property
    def root(self) -> Path: ...


class AssistantError(Exception):
    """A request about the assistants that cannot be done; the message is for the person."""


ClaudeBuild = tuple[Path, float | None]
"""One build of the Claude CLI: its path and when it was last written."""


class Assistants:
    def __init__(self, settings: SettingsStore, runtime: OdooRuntime | None) -> None:
        self._settings = settings
        self._runtime = runtime
        self.running = RunningSessions()
        self._lock = threading.Lock()
        self._seen: tuple[float, list[ProviderStatus]] | None = None
        self._claude_models: tuple[ClaudeBuild, list[Model]] | None = None
        self._usage = UsageCache()
        self._codex_usage: tuple[float, ProviderUsage] | None = None

    def statuses(self) -> list[ProviderStatus]:
        """Is each provider installed and logged in? Asks the CLIs themselves."""
        checked = [_check(provider) for provider in ALL_PROVIDERS]
        with self._lock:
            self._seen = (time.monotonic(), checked)
        return checked

    def _recent_statuses(self) -> list[ProviderStatus]:
        with self._lock:
            seen = self._seen
        if seen is not None and time.monotonic() - seen[0] < STATUS_FRESH:
            return seen[1]
        return self.statuses()

    def list_models(self) -> list[Model]:
        """Every provider's models; those of a provider that is not ready are locked."""
        statuses = self.statuses()
        ready = {s.provider for s in statuses if s.ready()}
        claude = next((s for s in statuses if s.provider is Provider.CLAUDE), None)
        listed = self._claude_listed(claude) if claude and claude.ready() else None
        catalogs: dict[Provider, list[Model]] = {}
        for checked in statuses:
            if checked.provider is Provider.CLAUDE or not checked.ready() or not checked.program:
                continue
            own = adapter(checked.provider).list_models(checked.program)
            if own is not None:
                catalogs[checked.provider] = own
        return all_models(lambda provider: provider in ready, listed, catalogs)

    def _claude_listed(self, claude: ProviderStatus) -> list[Model] | None:
        """What the installed Claude Code lists, asked once per build of the CLI."""
        assert claude.program is not None
        build = (claude.program, _modified(claude.program))
        with self._lock:
            if self._claude_models is not None and self._claude_models[0] == build:
                return self._claude_models[1]
        listed = adapter(Provider.CLAUDE).list_models(claude.program)
        if listed is not None:
            with self._lock:
                self._claude_models = (build, listed)
        return listed

    def ready_program(self, provider: Provider) -> Path | None:
        found = next((s for s in self.statuses() if s.provider == provider and s.ready()), None)
        return found.program if found else None

    def login(self, provider: Provider) -> None:
        """Open the provider's login in a terminal window."""
        found = next((s for s in self.statuses() if s.provider == provider), None)
        if found is None:
            raise AssistantError("Unknown assistant.")
        if found.program is None:
            raise AssistantError(f"{found.name} is not installed on this computer.")
        _open_in_terminal(adapter(provider).login_command(found.program))

    def usage(self, force: bool) -> list[ProviderUsage]:
        """`force` skips the one-minute reuse of the last answer."""
        return [
            self._claude_usage(force),
            usage.antigravity(),
            self._codex_plan(force),
        ]

    def _codex_plan(self, force: bool) -> ProviderUsage:
        with self._lock:
            cached = self._codex_usage
        if not force and cached is not None and time.monotonic() - cached[0] < STATUS_FRESH:
            return cached[1]
        program = locate("codex")
        result = codex_usage.fetch(program) if program else ProviderUsage(provider=Provider.CODEX)
        with self._lock:
            self._codex_usage = (time.monotonic(), result)
        return result

    def _claude_usage(self, force: bool) -> ProviderUsage:
        cached = self._usage.fresh_claude(force)
        if cached is not None:
            return cached
        sign_in = usage.read_claude_sign_in(usage.claude_credentials_path())
        if sign_in is None:
            return usage.claude_not_signed_in()
        try:
            outcome: usage.Windows | str = usage.fetch_claude(sign_in.access_token)
        except UsageError as e:
            outcome = str(e)
        return self._usage.record_claude(sign_in.plan, outcome, int(time.time() * 1000))

    def start_turn(
        self,
        workspace: Workspace,
        request: TurnRequest,
        on_event: Callable[[ChatEvent], None],
    ) -> None:
        """Start a turn in the background; its events go to `on_event`, always ending
        with one `Finished`. Raises TurnError when it cannot start, changing nothing."""
        session_id = request.session.id
        # Reserve before anything is persisted, so a rejected send changes nothing.
        reserved = self.running.reserve_turn(session_id)
        if reserved is None:
            raise AssistantError("The assistant is still answering in this session.")
        reservation, cancel = reserved
        try:
            config = self._prepare(request)
        except BaseException:
            reservation.release()
            raise
        threading.Thread(
            target=_run,
            args=(workspace, request),
            kwargs={
                "config": config,
                "reservation": reservation,
                "cancel": cancel,
                "on_event": on_event,
            },
            name=f"turn-{session_id}",
            daemon=True,
        ).start()

    def _prepare(self, request: TurnRequest) -> AssistantConfig:
        settings = self._settings.load()
        base = self._base_config(settings)
        try:
            return prepare_turn(base, settings, self._recent_statuses(), request, self._runtime)
        except AssistantNotReadyError:
            # The person may have just installed the assistant or logged in.
            return prepare_turn(base, settings, self.statuses(), request, self._runtime)

    def _base_config(self, settings: Settings) -> AssistantConfig:
        return AssistantConfig(
            program=Path("claude"),
            provider=Provider(settings.provider),
            diagram_tools=_mcp_program(),
            runtime_dir=self._runtime.root if self._runtime is not None else None,
            demo_data=settings.demo_data,
            default_version=settings.default_version,
        )


def _run(
    workspace: Workspace,
    request: TurnRequest,
    *,
    config: AssistantConfig,
    reservation: Reservation,
    cancel: threading.Event,
    on_event: Callable[[ChatEvent], None],
) -> None:
    try:
        last = chat.send_message(
            workspace,
            request.session.id,
            request.text,
            config,
            on_event=on_event,
            cancel=cancel,
        )
    except Exception as e:
        last = Finished(is_error=True, message=str(e) or "The turn stopped unexpectedly.")
    finally:
        # Free the session before announcing the end, so the UI can send right away.
        reservation.release()
    on_event(last)


def _check(provider: Provider) -> ProviderStatus:
    cli = adapter(provider)
    program = locate(cli.executable)
    return status(provider, program, program is not None and cli.is_logged_in(program))


def _modified(program: Path) -> float | None:
    try:
        return program.stat().st_mtime
    except OSError:
        return None


def _mcp_program() -> Path | None:
    """The diagram tools server installed with the app: next to its interpreter, else on PATH."""
    beside = Path(sys.executable).parent / MCP_PROGRAM
    if beside.is_file():
        return beside
    found = shutil.which(MCP_PROGRAM)
    return Path(found) if found else None


def _open_in_terminal(command: list[str]) -> None:
    terminal = next((t for t in map(locate, TERMINALS) if t is not None), None)
    if terminal is None:
        raise AssistantError(
            "No terminal app found. Run the login command yourself: " + " ".join(command)
        )
    try:
        subprocess.Popen(
            [str(terminal), *terminal_args(terminal, command)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as e:
        raise AssistantError(f"Could not open {terminal}: {e}") from e
