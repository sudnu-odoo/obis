import stat
import subprocess

from odoo_ai.runtime.github import GithubAccount


def fake_ssh(tmp_path, answer: str):
    script = tmp_path / "fake-ssh"
    (tmp_path / "ssh-answer").write_text(answer + "\n")
    script.write_text(f"#!/bin/sh\ncat '{tmp_path / 'ssh-answer'}' >&2\nexit 1\n")
    script.chmod(0o755)
    return str(script)


def test_the_key_is_made_once_and_only_the_person_can_read_it(tmp_path):
    account = GithubAccount(tmp_path / "ssh")
    first = account.key()
    assert first.public_key.startswith("ssh-ed25519 ")
    assert first.add_url == "https://github.com/settings/ssh/new?title=Obis"
    assert account.key() == first
    private = tmp_path / "ssh" / "id_ed25519"
    assert stat.S_IMODE(private.stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "ssh").stat().st_mode) == 0o700


def test_without_a_key_nothing_is_reachable_and_git_gets_no_key(tmp_path):
    account = GithubAccount(tmp_path / "ssh")
    assert account.access().model_dump() == {
        "community": False,
        "enterprise": False,
        "unreachable": False,
    }
    assert account.git_environment() == {"GIT_TERMINAL_PROMPT": "0"}


def test_a_key_github_knows_reads_enterprise_when_the_account_may(tmp_path):
    enterprise = tmp_path / "enterprise.git"
    subprocess.run(["git", "init", "-q", "--bare", str(enterprise)], check=True)
    hello = (
        "Hi someone! You've successfully authenticated, but GitHub does not provide shell access."
    )
    account = GithubAccount(
        tmp_path / "ssh", ssh=fake_ssh(tmp_path, hello), enterprise_url=str(enterprise)
    )
    account.key()
    access = account.access()
    assert access.community and access.enterprise
    blocked = GithubAccount(
        tmp_path / "ssh", ssh=fake_ssh(tmp_path, hello), enterprise_url=str(tmp_path / "none")
    )
    assert blocked.access().community and not blocked.access().enterprise


def test_a_key_not_added_yet_is_told_apart_from_github_not_answering(tmp_path):
    denied = GithubAccount(
        tmp_path / "ssh", ssh=fake_ssh(tmp_path, "git@github.com: Permission denied (publickey).")
    )
    denied.key()
    assert denied.access().model_dump() == {
        "community": False,
        "enterprise": False,
        "unreachable": False,
    }
    offline = GithubAccount(
        tmp_path / "ssh", ssh=fake_ssh(tmp_path, "ssh: Could not resolve hostname github.com")
    )
    assert offline.access().unreachable


def test_git_gets_the_key_and_github_host_key_for_one_command(tmp_path):
    account = GithubAccount(tmp_path / "ssh")
    account.key()
    command = account.git_environment()["GIT_SSH_COMMAND"]
    assert f"-i {tmp_path / 'ssh' / 'id_ed25519'}" in command
    assert "StrictHostKeyChecking=yes" in command and "BatchMode=yes" in command
    assert "-F /dev/null" in command and "IdentityAgent=none" in command
    assert (tmp_path / "ssh" / "known_hosts").read_text().startswith("github.com ssh-ed25519 ")


def test_the_runtime_shares_the_old_sign_in_for_app_updates(env):
    assert env.runtime.github_token() is None
    (env.runtime.root / "github-token").parent.mkdir(parents=True, exist_ok=True)
    (env.runtime.root / "github-token").write_text("gho_y\n")
    assert env.runtime.github_token() == "gho_y"
