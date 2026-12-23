from pathlib import Path

from odoo_ai.app.registry import to_json
from odoo_ai.core.providers import (
    Provider,
    ProviderStatus,
    claude_logged_in,
    login_command,
    terminal_args,
)


def test_claude_status_is_read_from_its_json():
    assert claude_logged_in('{"loggedIn": true, "authMethod": "claude.ai"}')
    assert not claude_logged_in('{"loggedIn": false}')
    assert not claude_logged_in("not json")


def test_login_commands():
    assert login_command(Provider.CLAUDE, Path("/bin/claude")) == ["/bin/claude", "auth", "login"]
    assert login_command(Provider.ANTIGRAVITY, Path("/bin/agy")) == ["/bin/agy"]


def test_gnome_terminal_runs_the_command_after_a_double_dash_and_stays_open():
    a = terminal_args(Path("/usr/bin/gnome-terminal"), ["/home/u/my bin/agy"])
    assert a[:3] == ["--", "sh", "-c"]
    assert "read _" in a[3]
    assert "Odoo AI Desktop" in a[3]
    # The path with a space is one argument, not part of the script.
    assert a[-1] == "/home/u/my bin/agy"


def test_other_terminals_use_their_own_flag():
    assert terminal_args(Path("/usr/bin/xterm"), ["x"])[0] == "-e"
    assert terminal_args(Path("/usr/bin/xfce4-terminal"), ["x"])[0] == "-x"


def test_ready_means_installed_and_logged_in():
    status = ProviderStatus(
        provider=Provider.CLAUDE, name="Claude", installed=True, logged_in=False
    )
    assert not status.ready()
    status.logged_in = True
    assert status.ready()


def test_the_ui_gets_no_program_path():
    status = ProviderStatus(
        provider=Provider.CLAUDE, name="Claude", installed=True, logged_in=True, program=Path("/x")
    )
    assert to_json(status) == {
        "provider": "claude",
        "name": "Claude",
        "installed": True,
        "loggedIn": True,
    }
