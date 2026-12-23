"""The runner against fake CLI scripts (no real AI involved)."""

import subprocess
import threading
import time
from pathlib import Path

from odoo_ai.core.claude import parse_line
from odoo_ai.core.events import ChatEvent, Finished
from odoo_ai.core.runner import CliTurn, run_turn

FIXTURE = Path(__file__).parents[1] / "fixtures" / "claude_read_tool.jsonl"


def turn(folder: Path, body: str) -> CliTurn:
    """The script runs through /bin/sh, so it needs no executable bit."""
    script = folder / "fake-claude"
    script.write_text(body + "\n")
    return CliTurn(
        program=Path("/bin/sh"),
        args=[str(script), "-p", "--flag", "value with spaces"],
        cwd=folder,
        prompt="Spec the delivery window\nplease",
    )


def collect(cli: CliTurn, cancel: threading.Event | None = None) -> list[ChatEvent]:
    events: list[ChatEvent] = []
    run_turn(cli, parse_line, events.append, cancel or threading.Event())
    return events


def finished(events: list[ChatEvent]) -> list[Finished]:
    return [e for e in events if isinstance(e, Finished)]


def error_message(events: list[ChatEvent]) -> str:
    last = events[-1]
    assert isinstance(last, Finished) and last.is_error and last.message, last
    return last.message


def test_streams_events_and_passes_prompt_args_and_cwd(tmp_path):
    body = f"""cat > stdin.txt; printf '%s\\n' "$@" > args.txt; pwd > cwd.txt; cat '{FIXTURE}'"""
    events = collect(turn(tmp_path, body))
    expected = [e for line in FIXTURE.read_text().splitlines() for e in parse_line(line)]
    assert events == expected
    assert (tmp_path / "stdin.txt").read_text() == "Spec the delivery window\nplease"
    assert (tmp_path / "args.txt").read_text() == "-p\n--flag\nvalue with spaces\n"
    assert (tmp_path / "cwd.txt").read_text().strip() == str(tmp_path.resolve())


def test_crash_reports_stderr(tmp_path):
    events = collect(
        turn(tmp_path, "cat >/dev/null; echo 'Not logged in. Please run /login' >&2; exit 1")
    )
    assert len(finished(events)) == 1
    assert "Not logged in" in error_message(events)


def test_clean_exit_without_result_is_an_error(tmp_path):
    events = collect(turn(tmp_path, "cat >/dev/null; exit 0"))
    assert len(finished(events)) == 1
    assert "ended unexpectedly" in error_message(events)


def test_result_followed_by_nonzero_exit_finishes_once(tmp_path):
    events = collect(turn(tmp_path, f"cat >/dev/null; cat '{FIXTURE}'; exit 3"))
    assert finished(events) == [Finished(is_error=False, message=None)]


def test_missing_program_is_reported(tmp_path):
    cli = turn(tmp_path, "")
    missing = CliTurn(tmp_path / "no-such-cli", cli.args, cli.cwd, cli.prompt)
    events = collect(missing)
    assert len(events) == 1
    assert "could not be started" in error_message(events)


def test_cancel_kills_the_process(tmp_path):
    # `sleep` runs as a grandchild; it must die with the CLI, not linger.
    cli = turn(tmp_path, "cat >/dev/null; sleep 30.4242; echo after")
    cancel = threading.Event()
    start = time.monotonic()
    threading.Timer(0.2, cancel.set).start()
    events = collect(cli, cancel)
    assert time.monotonic() - start < 5
    assert events == [Finished(is_error=True, message="Stopped.")]
    time.sleep(0.1)
    lingering = subprocess.run(
        ["pgrep", "-f", "sleep 30.4242"], capture_output=True, text=True, check=False
    )
    assert lingering.stdout == "", "child process survived cancel"
