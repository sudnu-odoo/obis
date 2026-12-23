import threading
from pathlib import Path

import httpx
import pytest

from odoo_ai.runtime.docker_engine import EngineState
from odoo_ai.runtime.errors import OdooError
from odoo_ai.runtime.github import GithubAccount
from odoo_ai.runtime.setup import FIRST_VERSION, Machine, Setup, TaskRegistry, finished, running
from odoo_ai.runtime.sources import Edition
from odoo_ai.runtime.system import SystemProbe


class Events(list):
    def __call__(self, event, payload):
        self.append((event, payload.model_dump(by_alias=True)))

    def of(self, key):
        return [p["task"] for _, p in self if p["key"] == key]


def make_setup(env, probe=None, elevate=None):
    events = Events()
    machine = Machine(
        system=probe or (lambda: SystemProbe(postgres_running=env.engine.postgres)),
        elevate=elevate or (lambda script: ""),
        home=env.dir,
        user="ana",
    )
    return Setup(env.runtime, events, machine, spawn=lambda work: work()), events


def test_concurrent_starts_claim_a_task_once_and_allow_retry_after_failure():
    tasks = TaskRegistry()
    barrier = threading.Barrier(8)
    started = []

    def claim():
        barrier.wait()
        started.append(tasks.start("community:19.0", running(0, "Downloading…")))

    workers = [threading.Thread(target=claim) for _ in range(8)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert started.count(True) == 1
    tasks.update("community:19.0", finished("failed", "Offline"))
    assert tasks.start("community:19.0", running(0, "Retrying…"))
    assert tasks.start("community:18.0", running(0, "Downloading…"))


def test_the_first_launch_downloads_the_newest_odoo_by_itself(env):
    setup, events = make_setup(env)
    setup.start_upkeep()
    task = events.of(f"community:{FIRST_VERSION}")
    assert task[0] == {"state": "running", "progress": 0, "message": "Downloading…"}
    assert {
        "state": "running",
        "progress": None,
        "message": "Preparing Odoo… (a few minutes)",
    } in task
    assert task[-1]["state"] == "done"
    assert all(event == "setup-progress" for event, _ in events)
    assert env.runtime.ready_versions() == [FIRST_VERSION]
    assert env.runtime.python_ready(FIRST_VERSION) and env.engine.postgres
    events.clear()
    setup.start_upkeep()
    assert events == [], "nothing to download once a version is here"


def test_a_download_without_the_engine_fails_with_a_plain_message(env):
    env.engine.state_now = EngineState.STOPPED
    setup, events = make_setup(env)
    setup.download_odoo("19.0", Edition.COMMUNITY)
    last = events.of("community:19.0")[-1]
    assert last == {
        "state": "failed",
        "progress": None,
        "message": "The Odoo engine isn't running.",
    }
    assert setup.status(ai_ready=True).tasks["community:19.0"].state == "failed"


def test_no_access_to_enterprise_is_its_own_state(env, tmp_path):
    env.runtime.enterprise_git_url = str(tmp_path / "nowhere.git")
    setup, events = make_setup(env)
    setup.download_odoo("19.0", Edition.ENTERPRISE)
    assert events.of("enterprise:19.0")[-1]["state"] == "noAccess"


def test_install_tools_starts_the_engine_with_one_password_then_the_database_server(env):
    env.engine.state_now = EngineState.STOPPED
    scripts = []

    def elevate(script):
        scripts.append(script)
        env.engine.state_now = EngineState.READY
        return ""

    def probe():
        return SystemProbe(engine=env.engine.state_now, postgres_running=env.engine.postgres)

    setup, events = make_setup(env, probe, elevate)
    setup.install_tools()
    assert len(scripts) == 1 and "docker" in scripts[0]
    assert env.engine.postgres
    assert events.of("tools")[-1] == {
        "state": "done",
        "progress": None,
        "message": "Everything is ready.",
    }


def test_install_tools_reports_what_it_could_not_fix(env):
    setup, events = make_setup(env, lambda: SystemProbe(engine=EngineState.NO_ACCESS))
    with pytest.raises(OdooError, match="not allowed to use the Odoo engine"):
        setup.install_tools()
    assert events.of("tools")[-1]["state"] == "failed"


def test_repairing_the_database_server_keeps_its_databases(env):
    name = env.runtime.ensure_database("19.0", [], True)
    setup, _ = make_setup(env)
    setup.repair_postgres()
    assert env.engine.postgres_starts == 2
    assert name in env.runtime.databases()


def test_prepare_odoo_downloads_the_engine_with_progress(env):
    setup, events = make_setup(env)
    with pytest.raises(OdooError, match="not on this computer"):
        setup.prepare_odoo("20.0")
    env.runtime.ensure_source("20.0")
    setup.prepare_odoo("20.0")
    task = events.of("python:20.0")
    assert [t["progress"] for t in task[:-1]] == [0, 100]
    assert task[-1]["message"] == "Ready."


def test_the_setup_status_lists_versions_and_the_computer(env):
    env.runtime.ensure_source("19.0")
    setup, _ = make_setup(env)
    status = setup.status(ai_ready=False).model_dump(by_alias=True)
    assert set(status) == {"system", "versions", "sources", "broken", "found", "aiReady", "tasks"}
    assert status["versions"] == ["19.0"]
    assert status["sources"][0]["community"] == {"state": "ready", "linked": False}
    assert status["sources"][0]["enterprise"] == {"state": "missing"}
    assert set(status["sources"][0]) == {
        "version",
        "community",
        "enterprise",
        "updated",
        "sizeBytes",
        "communityPath",
        "enterprisePath",
        "pythonReady",
    }


def test_github_connect_gives_the_code_then_downloads_enterprise(env, monkeypatch):
    answers = [
        {
            "device_code": "d",
            "user_code": "WXYZ-0000",
            "verification_uri": "https://github.com/login/device",
            "expires_in": 60,
            "interval": 0,
        },
        {"access_token": "gho_t"},
    ]

    def handle(request):
        if request.url.host == "api.github.com":
            return httpx.Response(200)
        return httpx.Response(200, json=answers.pop(0))

    env.runtime.github = GithubAccount(
        env.runtime.root / "github-token", http=httpx.Client(transport=httpx.MockTransport(handle))
    )
    env.runtime.ensure_source("19.0")
    setup, events = make_setup(env)
    device = setup.github_connect()
    assert device.user_code == "WXYZ-0000" and device.device_code == ""
    github = events.of("github")
    assert github[0]["message"] == "Type the code WXYZ-0000 on https://github.com/login/device"
    assert github[-1] == {"state": "done", "progress": None, "message": "GitHub is connected."}
    assert events.of("enterprise:19.0")[-1]["state"] == "done"
    status = setup.github_status()
    assert status.connected and status.enterprise and status.installed


def test_versions_and_published_versions(env):
    setup, _ = make_setup(env)
    env.runtime.ensure_source("17.0")
    versions = setup.odoo_versions().model_dump(by_alias=True)
    assert versions["downloadsFolder"] == str(env.dir / "odoo-versions")
    assert [v["version"] for v in versions["downloaded"]] == ["17.0"]
    published = setup.odoo_published_versions().model_dump(by_alias=True)
    assert published == {
        "available": ["20.0", "19.0", "saas-18.2", "18.0", "17.0"],
        "latestSaas": "saas-18.2",
    }


def test_the_report_names_failed_steps(env):
    env.engine.state_now = EngineState.STOPPED
    setup, _ = make_setup(env)
    setup.download_odoo("19.0", Edition.COMMUNITY)
    text = setup.report([], "0.1.0")
    assert "community:19.0: The Odoo engine isn't running." in text
    assert str(Path.home()) not in text or str(Path.home()) == "/"
