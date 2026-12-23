"""Against a real Docker and GitHub: downloads Odoo 19.0 (source and engine), creates a
fresh database and serves it. Slow the first time; run with `pytest -m live`."""

import httpx
import pytest

from odoo_ai.runtime.docker_engine import DockerEngine, EngineState
from odoo_ai.runtime.runtime import Runtime

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def runtime(tmp_path_factory):
    engine = DockerEngine()
    if engine.state() is not EngineState.READY:
        pytest.skip("Docker is not reachable")
    rt = Runtime(tmp_path_factory.mktemp("live") / "runtime", engine=engine)
    yield rt
    rt.stop_all()


def test_the_versions_on_github_are_listed(runtime):
    assert "17.0" in runtime.available_versions()


def test_real_runtime_creates_and_serves_a_fresh_database(runtime):
    db = runtime.ensure_database("19.0", ["contacts"], True)
    assert db in runtime.databases()
    running = runtime.ensure_running("19.0", db)
    page = httpx.get(f"{running.url()}/web/login", timeout=30)
    assert page.status_code == 200 and 'name="login"' in page.text
    runtime.delete_database(db)
