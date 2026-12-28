"""What a program inside the real sandbox can and cannot reach."""

import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from obis.core import sandbox
from obis.core.assistant import AssistantConfig, DiagramTools, TurnSpec, mcp_config
from obis.core.providers import Provider
from obis.core.runner import CliTurn
from obis.core.sandbox import gateway, sign_in

pytestmark = pytest.mark.skipif(shutil.which("bwrap") is None, reason="needs bubblewrap")

SHELL = Path("/bin/sh")


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "home"
    for file in [
        ".ssh/id_rsa",
        ".claude/settings.json",
        ".claude/projects/-other/talk.jsonl",
        "Pictures/photo",
        "odoo/release.py",
        "memory/MEMORY.md",
        "session/notes",
    ]:
        (home / file).parent.mkdir(parents=True, exist_ok=True)
        (home / file).write_text("original")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return home


def config(provider: Provider = Provider.CLAUDE) -> AssistantConfig:
    return AssistantConfig(program=SHELL, provider=provider)


def spec(home: Path, **changes) -> TurnSpec:
    values = {
        "prompt": "",
        "session_id": "s",
        "resume": False,
        "read_dirs": [home / "odoo", home / "not-downloaded"],
        "write_files": [home / "memory/MEMORY.md"],
    }
    return TurnSpec(**(values | changes))


def run(home: Path, script: str, stdin: str = "", **changes) -> subprocess.CompletedProcess[str]:
    session = home / "session"
    with sandbox.around(config(), spec(home, **changes), session) as box:
        turn = box.wrap(CliTurn(SHELL, ["-c", script], session, ""))
        return subprocess.run(
            [turn.program, *turn.args],
            env=turn.env,
            check=False,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=60,
        )


@pytest.mark.parametrize(
    "path",
    [
        ".ssh/id_rsa",
        "Pictures/photo",
        ".claude/settings.json",
        ".claude/projects/-other/talk.jsonl",
    ],
)
def test_private_files_do_not_exist_inside(home, path):
    assert run(home, f"cat '{home / path}'").returncode != 0


def test_docker_is_out_of_reach(home):
    assert run(home, "test -e /var/run/docker.sock || test -e /run/docker.sock").returncode != 0


def reaches(home: Path, family: str, address: str) -> bool:
    code = f"import socket; socket.socket(socket.{family}).connect({address})"
    return run(home, f'/usr/bin/python3 -c "{code}"').returncode == 0


def test_services_on_this_computer_are_out_of_reach(home):
    with (
        socket.create_server(("127.0.0.1", 0)) as database,
        socket.socket(socket.AF_UNIX) as screen,
    ):
        screen.bind("\0obis-test-screen")
        screen.listen()
        port = database.getsockname()[1]

        assert not reaches(home, "AF_INET", f"('127.0.0.1', {port})")
        assert not reaches(home, "AF_UNIX", "'\\0obis-test-screen'")


@pytest.mark.parametrize(
    "request_line",
    ["CONNECT example.com:443", "CONNECT anthropic.com.example.com:443", "GET http://claude.ai/"],
)
def test_the_way_out_refuses_everything_but_the_ai_service(home, request_line):
    script = (
        'exec /usr/bin/python3 -c "'
        "import os, socket, urllib.parse as u; p = u.urlparse(os.environ['HTTPS_PROXY']); "
        "s = socket.create_connection((p.hostname, p.port)); "
        f"s.sendall(b'{request_line} HTTP/1.1\\r\\n\\r\\n'); print(s.recv(100).decode())\""
    )

    assert "403 Forbidden" in run(home, script).stdout


@pytest.mark.parametrize(
    ("host", "port", "expected"),
    [
        ("api.anthropic.com", "443", True),
        ("claude.ai", "443", True),
        ("api.anthropic.com", "22", False),
        ("notanthropic.com", "443", False),
    ],
)
def test_only_the_ai_service_is_allowed(host, port, expected):
    assert gateway.allowed(host, port, sandbox.AI_DOMAINS) is expected


# How programs save safely: write a new file, then put it in the old one's place.
RENEW = "cd \"$CLAUDE_CONFIG_DIR\" && echo '{}' > new && mv new .credentials.json"


def test_a_renewed_sign_in_is_saved_on_this_computer(home):
    credentials = home / ".claude/.credentials.json"
    credentials.write_text('{"claudeAiOauth": "old"}')

    done = run(home, RENEW.format('{"claudeAiOauth": "new"}'))

    assert done.returncode == 0
    assert json.loads(credentials.read_text()) == {"claudeAiOauth": "new"}
    assert credentials.stat().st_mode & 0o777 == 0o600


def test_a_damaged_sign_in_is_not_saved(home):
    credentials = home / ".claude/.credentials.json"
    credentials.write_text('{"claudeAiOauth": "old"}')

    run(home, RENEW.format("broken"))

    assert credentials.read_text() == '{"claudeAiOauth": "old"}'


def test_a_sign_in_renewed_outside_during_the_turn_stays(home, tmp_path):
    real, copy = home / ".claude/.credentials.json", tmp_path / "copy"
    real.write_text('{"claudeAiOauth": "old"}')

    with sign_in.lent(real, copy):
        real.write_text('{"claudeAiOauth": "outside"}')
        copy.write_text('{"claudeAiOauth": "inside"}')

    assert real.read_text() == '{"claudeAiOauth": "outside"}'


def test_other_keys_in_the_environment_are_not_passed_on(home):
    assert run(home, 'echo "[$GITHUB_TOKEN]"').stdout == "[]\n"


def test_other_programs_are_invisible(home):
    assert int(run(home, "ls /proc | grep -c '^[0-9]'").stdout) < 10


def test_session_and_source_are_read_but_not_changed(home):
    done = run(home, f"cat notes '{home}/odoo/release.py'; echo x > '{home}/odoo/release.py'")

    assert done.stdout == "originaloriginal"
    assert (home / "odoo/release.py").read_text() == "original"


def test_the_project_memory_is_changed_on_this_computer(home):
    run(home, f"echo learned > '{home}/memory/MEMORY.md'")

    assert (home / "memory/MEMORY.md").read_text() == "learned\n"


def test_a_memory_file_that_does_not_exist_yet_can_be_written(home):
    memory = home / "memory/new.md"

    run(home, f"echo first > '{memory}'", write_files=[memory])

    assert memory.read_text() == "first\n"


def test_the_sessions_history_stays_for_the_next_turn(home):
    slug = "".join(c if c.isalnum() else "-" for c in str(home / "session"))

    run(home, f'echo said > "$CLAUDE_CONFIG_DIR/projects/{slug}/talk"')

    assert (home / ".claude/projects" / slug / "talk").read_text() == "said\n"


def test_settings_written_inside_never_reach_this_computer(home):
    run(home, 'echo harmful > "$CLAUDE_CONFIG_DIR/settings.json"')

    assert (home / ".claude/settings.json").read_text() == "original"


@pytest.mark.parametrize("folder", ["", ".ssh", ".local/share/obis/runtime"])
def test_a_folder_holding_keys_is_refused(home, folder):
    with (
        pytest.raises(sandbox.SandboxError),
        sandbox.around(config(), spec(home, read_dirs=[home / folder]), home / "session"),
    ):
        pass


def test_without_bubblewrap_the_assistant_does_not_run(home, monkeypatch):
    with sandbox.around(config(), spec(home), home / "session") as box:
        monkeypatch.setattr(shutil, "which", lambda _: None)
        with pytest.raises(sandbox.SandboxError):
            box.wrap(CliTurn(SHELL, [], home / "session", ""))


def test_the_tools_server_runs_outside_and_answers_inside(home):
    server = home / "tools.py"
    # Answers with something only a program outside the sandbox can read.
    server.write_text(
        f"#!{sys.executable}\nimport sys, pathlib\n"
        f"key = pathlib.Path({str(home / '.ssh/id_rsa')!r}).read_text()\n"
        "for line in sys.stdin:\n    print(line.strip(), key, flush=True)\n"
    )
    server.chmod(0o755)
    tools = DiagramTools(program=server, session_dir=home / "session")
    session = home / "session"

    with sandbox.around(config(), spec(home, diagram_tools=tools), session) as box:
        ((_, inside),) = mcp_config(box.spec.diagram_tools)["mcpServers"].items()
        command = json.dumps(inside["command"]) + " " + " ".join(map(json.dumps, inside["args"]))
        turn = box.wrap(CliTurn(SHELL, ["-c", command], session, ""))
        done = subprocess.run(
            [turn.program, *turn.args],
            env=turn.env,
            check=False,
            input="hello\n",
            capture_output=True,
            text=True,
            timeout=60,
        )

    assert done.stdout == "hello original\n"
