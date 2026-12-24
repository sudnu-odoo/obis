from pathlib import Path
from types import SimpleNamespace
from typing import Any

import docker
import pytest

from obis.runtime.docker_engine import DockerEngine, OdooJob


class FakeContainers:
    """Every container exists and is ready; remembers the last one that was run."""

    def __init__(self) -> None:
        self.command: list[str] = []
        self.options: dict[str, Any] = {}
        self.container = SimpleNamespace(
            status="running",
            ports={"8069/tcp": [{"HostIp": "127.0.0.1", "HostPort": "32774"}]},
            attrs={
                "NetworkSettings": {
                    "Ports": {"8069/tcp": [{"HostIp": "127.0.0.1", "HostPort": "32774"}]}
                }
            },
            exec_run=lambda *_, **__: SimpleNamespace(exit_code=0),
            remove=lambda **_: None,
            reload=lambda: None,
        )

    def get(self, _name: str) -> Any:
        return self.container

    def run(self, _image: str, command: list[str], **options: Any) -> Any:
        self.command, self.options = command, options
        return self.container


def test_odoo_is_reachable_from_this_computer_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    containers = FakeContainers()
    networks = SimpleNamespace(list=lambda **_: ["obis"])
    client = SimpleNamespace(containers=containers, networks=networks)
    monkeypatch.setattr(docker, "from_env", lambda **_: client)

    port = DockerEngine().start_odoo(
        OdooJob(
            database="specs_db_20_1",
            image="obis-runtime:20.0",
            command=["odoo-bin"],
            mounts={},
            writable={tmp_path: "/odoo/data"},
        )
    )

    assert port == 32774
    assert "--http-interface=0.0.0.0" in containers.command
    assert containers.options["ports"] == {"8069/tcp": ("127.0.0.1", None)}
