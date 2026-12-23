"""Reaching Odoo's repositories on GitHub with a key the app makes for the person.

Odoo's GitHub organisation blocks outside sign-in apps, but not the keys its members
add to their own account. So the app makes one key per computer, the person adds it on
github.com once, and git uses it through its environment for one command at a time.
Community is public and downloads without it.
"""

from __future__ import annotations

import os
import socket
import subprocess
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict

from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.models import CamelModel

SSH_HOST = "github.com"
ENTERPRISE_SSH_URL = "git@github.com:odoo/enterprise.git"
# github.com's published host key, so the first connection never asks the person to
# trust an unknown server.
GITHUB_HOST_KEY = (
    "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
)
ADD_KEY_URL = "https://github.com/settings/ssh/new"
TIMEOUT = 20


class GithubAccess(BaseModel):
    """What the person's key can read."""

    model_config = ConfigDict(frozen=True)

    community: bool = False
    """The key is on a GitHub account."""
    enterprise: bool = False
    unreachable: bool = False
    """GitHub did not answer (offline, or blocked by the network)."""


class GithubKey(CamelModel):
    """What the person pastes on GitHub's "Add new SSH key" page."""

    public_key: str
    add_url: str


class GithubAccount:
    """The computer's key for GitHub: making it, and what it can read."""

    def __init__(
        self, ssh_dir: Path, ssh: str = "ssh", enterprise_url: str = ENTERPRISE_SSH_URL
    ) -> None:
        self._dir = ssh_dir
        self._ssh = ssh
        self._enterprise_url = enterprise_url
        self._key = ssh_dir / "id_ed25519"
        self._known_hosts = ssh_dir / "known_hosts"

    def key(self) -> GithubKey:
        """The public key, made the first time."""
        if not self._key.is_file():
            self._make_key()
        public = self._key.with_suffix(".pub").read_text().strip()
        return GithubKey(public_key=public, add_url=f"{ADD_KEY_URL}?title={quote('Obis')}")

    def access(self) -> GithubAccess:
        if not self._key.is_file():
            return GithubAccess()
        try:
            greeting = self._ssh_greeting()
        except (subprocess.TimeoutExpired, OSError):
            return GithubAccess(unreachable=True)
        if "successfully authenticated" not in greeting:
            return GithubAccess(unreachable=_unreachable(greeting))
        return GithubAccess(community=True, enterprise=self._reads(self._enterprise_url))

    def git_environment(self) -> dict[str, str]:
        """Variables giving git the key for github.com, for one command."""
        env = {"GIT_TERMINAL_PROMPT": "0"}
        if self._key.is_file():
            env["GIT_SSH_COMMAND"] = " ".join(self._ssh_command())
        return env

    def _make_key(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        comment = f"Obis on {socket.gethostname()}"
        done = subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(self._key)],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        if done.returncode != 0:
            raise OdooError(f"Could not make the GitHub key: {done.stderr.strip()}")

    def _ssh_command(self) -> list[str]:
        self._known_hosts.write_text(GITHUB_HOST_KEY + "\n")
        return [
            self._ssh,
            # Only the app's key: never the person's own ssh config, keys or agent.
            "-F",
            "/dev/null",
            "-o",
            "IdentityAgent=none",
            "-i",
            str(self._key),
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            f"UserKnownHostsFile={self._known_hosts}",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "BatchMode=yes",
            "-o",
            f"ConnectTimeout={TIMEOUT}",
        ]

    def _ssh_greeting(self) -> str:
        # GitHub answers "Hi <name>! You've successfully authenticated" and closes.
        done = subprocess.run(
            [*self._ssh_command(), "-T", f"git@{SSH_HOST}"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=TIMEOUT + 5,
        )
        return done.stdout + done.stderr

    def _reads(self, url: str) -> bool:
        done = subprocess.run(
            ["git", "ls-remote", url, "HEAD"],
            env=_without_git_variables() | self.git_environment(),
            capture_output=True,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=TIMEOUT + 5,
        )
        return done.returncode == 0


def _unreachable(greeting: str) -> bool:
    return any(
        sign in greeting
        for sign in (
            "Could not resolve",
            "timed out",
            "Network is unreachable",
            "Connection refused",
        )
    )


def _without_git_variables() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
