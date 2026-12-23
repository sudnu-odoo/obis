import json
import stat
import subprocess
from urllib.parse import parse_qs

import httpx
import pytest

from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.github import GithubAccount


def github(answers: list[dict], api: dict[str, int] | None = None):
    asked: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response((api or {}).get(request.url.path, 404))
        asked.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(200, json=answers.pop(0))

    return httpx.Client(transport=httpx.MockTransport(handle)), asked


DEVICE = {
    "device_code": "dev-123",
    "user_code": "ABCD-1234",
    "verification_uri": "https://github.com/login/device",
    "expires_in": 900,
    "interval": 5,
}


def test_the_sign_in_shows_a_code_and_keeps_the_token_private(tmp_path):
    http, asked = github(
        [
            DEVICE,
            {"error": "authorization_pending"},
            {"error": "slow_down"},
            {"access_token": "gho_secret"},
        ]
    )
    account = GithubAccount(tmp_path / "token", http=http, client_id="app")
    device = account.start_sign_in()
    assert (device.user_code, device.verification_uri) == (
        "ABCD-1234",
        "https://github.com/login/device",
    )
    assert asked[0] == {"client_id": "app", "scope": "repo"}
    waits: list[float] = []
    account.finish_sign_in(device, sleep=waits.append)
    assert waits == [5, 5, 10]
    assert asked[-1]["device_code"] == "dev-123"
    assert account.token() == "gho_secret"
    assert stat.S_IMODE((tmp_path / "token").stat().st_mode) == 0o600


def test_the_code_given_to_the_ui_never_holds_the_device_secret(tmp_path):
    http, _ = github([DEVICE])
    device = GithubAccount(tmp_path / "t", http=http).start_sign_in().public()
    shown = device.model_dump(by_alias=True)
    assert shown["userCode"] == "ABCD-1234" and shown["verificationUri"]
    assert "dev-123" not in json.dumps(shown)


@pytest.mark.parametrize(
    ("error", "said"),
    [("access_denied", "cancelled"), ("expired_token", "expired"), ("bad", "refused")],
)
def test_a_refused_sign_in_says_why_and_keeps_nothing(tmp_path, error, said):
    http, _ = github([DEVICE, {"error": error}])
    account = GithubAccount(tmp_path / "token", http=http)
    with pytest.raises(OdooError, match=said):
        account.finish_sign_in(account.start_sign_in(), sleep=lambda _: None)
    assert account.token() is None


def test_access_is_tested_for_enterprise_with_the_token(tmp_path):
    http, _ = github([], api={"/user": 200, "/repos/odoo/enterprise": 200})
    account = GithubAccount(tmp_path / "token", http=http)
    assert not account.access().community
    (tmp_path / "token").write_text("gho_x")
    access = account.access()
    assert access.community and access.enterprise and not access.unreachable
    http, _ = github([], api={"/user": 200})
    assert not GithubAccount(tmp_path / "token", http=http).access().enterprise


def test_github_not_answering_is_told_apart_from_no_access(tmp_path):
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    (tmp_path / "token").write_text("gho_x")
    account = GithubAccount(
        tmp_path / "token", http=httpx.Client(transport=httpx.MockTransport(offline))
    )
    assert account.access().unreachable


def test_git_gets_the_token_without_it_landing_in_any_config(tmp_path):
    (tmp_path / "token").write_text("gho_x")
    env = GithubAccount(tmp_path / "token").git_environment()
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert env["GIT_CONFIG_VALUE_0"].startswith("AUTHORIZATION: basic ")
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "status"],
        env=env | {"PATH": "/usr/bin:/bin"},
        check=True,
        capture_output=True,
    )
    assert "gho_x" not in (repo / ".git" / "config").read_text()
    assert GithubAccount(tmp_path / "none").git_environment() == {"GIT_TERMINAL_PROMPT": "0"}


def test_the_runtime_shares_the_token_for_app_updates(env):
    assert env.runtime.github_token() is None
    (env.runtime.root / "github-token").parent.mkdir(parents=True, exist_ok=True)
    (env.runtime.root / "github-token").write_text("gho_y\n")
    assert env.runtime.github_token() == "gho_y"
