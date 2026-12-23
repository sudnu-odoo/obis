"""Signing in to GitHub with the device flow, inside the app, over HTTPS only.

The person gets a short code, types it on github.com/login/device, and the app
keeps the token in a file only they can read. Git receives it through its
environment for one command at a time; it is never written in a repository's config.
"""

from __future__ import annotations

import base64
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict

from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.models import CamelModel

GITHUB_CLIENT_ID = "TODO-register-oauth-app"
"""The OAuth App registered for Odoo AI Desktop (device flow enabled)."""
# Reading the private Enterprise repository needs `repo`: OAuth Apps have no narrower
# scope for private repositories.
SCOPE = "repo"
DEVICE_CODE_URL = "https://github.com/login/device/code"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API_URL = "https://api.github.com"
ENTERPRISE_REPOSITORY = "odoo/enterprise"
GITHUB_HOST = "https://github.com/"


class GithubAccess(BaseModel):
    """What the signed-in account can read."""

    model_config = ConfigDict(frozen=True)

    community: bool = False
    enterprise: bool = False
    unreachable: bool = False
    """GitHub did not answer (offline, or blocked by the network)."""


class DeviceCode(CamelModel):
    """What the person needs to approve the sign-in on GitHub."""

    user_code: str
    verification_uri: str
    expires_in: int
    device_code: str = ""
    interval: int = 5

    def public(self) -> DeviceCode:
        return self.model_copy(update={"device_code": ""})


@dataclass(frozen=True)
class _Poll:
    token: str | None = None
    slow_down: bool = False


class GithubAccount:
    """The person's GitHub sign-in: getting it, keeping it, and what it can read."""

    def __init__(
        self,
        token_file: Path,
        http: httpx.Client | None = None,
        client_id: str = GITHUB_CLIENT_ID,
    ) -> None:
        self._token_file = token_file
        self._http = http or httpx.Client(timeout=20)
        self._client_id = client_id

    def token(self) -> str | None:
        try:
            return self._token_file.read_text().strip() or None
        except FileNotFoundError:
            return None

    def start_sign_in(self) -> DeviceCode:
        answer = self._post(DEVICE_CODE_URL, {"client_id": self._client_id, "scope": SCOPE})
        if "device_code" not in answer:
            raise OdooError(f"GitHub refused the sign-in: {answer.get('error', 'unknown error')}.")
        return DeviceCode.model_validate(answer)

    def finish_sign_in(
        self, device: DeviceCode, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        """Wait until the person approves the code on GitHub, then keep the token."""
        interval = float(device.interval)
        deadline = time.monotonic() + device.expires_in
        while time.monotonic() < deadline:
            sleep(interval)
            poll = self._poll(device)
            if poll.token:
                self._save(poll.token)
                return
            if poll.slow_down:
                interval += 5
        raise OdooError("The GitHub code expired: connect again to get a new one.")

    def access(self) -> GithubAccess:
        token = self.token()
        if token is None:
            return GithubAccess()
        try:
            signed_in = self._get("/user", token) == 200
            enterprise = signed_in and self._get(f"/repos/{ENTERPRISE_REPOSITORY}", token) == 200
        except httpx.TransportError:
            return GithubAccess(unreachable=True)
        return GithubAccess(community=signed_in, enterprise=enterprise)

    def git_environment(self) -> dict[str, str]:
        """Variables giving git the token for github.com, for one command."""
        env = {"GIT_TERMINAL_PROMPT": "0"}
        token = self.token()
        if token:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env |= {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"http.{GITHUB_HOST}.extraheader",
                "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
            }
        return env

    def _poll(self, device: DeviceCode) -> _Poll:
        answer = self._post(
            TOKEN_URL,
            {
                "client_id": self._client_id,
                "device_code": device.device_code,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            },
        )
        if "access_token" in answer:
            return _Poll(token=answer["access_token"])
        error = answer.get("error")
        if error == "authorization_pending":
            return _Poll()
        if error == "slow_down":
            return _Poll(slow_down=True)
        if error == "access_denied":
            raise OdooError("The GitHub sign-in was cancelled.")
        if error == "expired_token":
            raise OdooError("The GitHub code expired: connect again to get a new one.")
        raise OdooError(f"GitHub refused the sign-in: {error}.")

    def _post(self, url: str, data: dict[str, str]) -> dict[str, str]:
        try:
            response = self._http.post(url, data=data, headers={"Accept": "application/json"})
        except httpx.TransportError as error:
            raise OdooError("GitHub does not answer: check the internet connection.") from error
        return dict(response.json())

    def _get(self, path: str, token: str) -> int:
        response = self._http.get(
            f"{API_URL}{path}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
        return response.status_code

    def _save(self, token: str) -> None:
        self._token_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._token_file.with_suffix(".tmp")
        temporary.unlink(missing_ok=True)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as file:
            file.write(token)
        temporary.replace(self._token_file)
