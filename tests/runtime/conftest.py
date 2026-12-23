from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from runtime_fakes import FakeEngine

from odoo_ai.runtime import images
from odoo_ai.runtime.github import GithubAccess, GithubKey
from odoo_ai.runtime.images import runtime_image
from odoo_ai.runtime.runtime import Runtime

VERSIONS = ("17.0", "saas-18.2", "18.0", "19.0", "20.0", "16.0", "master")


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def release_py(version: str) -> str:
    major, minor = version.removeprefix("saas-").split(".")
    major = f"'saas~{major}'" if version.startswith("saas-") else major
    return f"version_info = ({major}, {minor}, 0, 'final', 0, '')\n"


def community_files(folder: Path, version: str) -> None:
    (folder / "odoo" / "addons" / "base").mkdir(parents=True)
    (folder / "odoo" / "addons" / "base" / "__manifest__.py").write_text("{}")
    (folder / "odoo-bin").write_text("#!/usr/bin/env python3\n")
    (folder / "requirements.txt").write_text("lxml\n")
    (folder / "odoo" / "release.py").write_text(release_py(version))
    for module in ("sale", "stock", "web"):
        (folder / "addons" / module).mkdir(parents=True)
        (folder / "addons" / module / "__manifest__.py").write_text("{}")


def enterprise_files(folder: Path, version: str) -> None:
    for module in ("web_enterprise", "sale_subscription"):
        (folder / module).mkdir(parents=True)
        (folder / module / "__manifest__.py").write_text(f"{{'version': '{version}'}}")


def make_remote(root: Path, fill, versions: tuple[str, ...] = VERSIONS) -> Path:  # type: ignore[no-untyped-def]
    work, bare = root / "work", root / "remote.git"
    work.mkdir(parents=True)
    git("init", "-q", "-b", "main", str(work))
    for version in versions:
        git("checkout", "-q", "--orphan", version, cwd=work)
        git("rm", "-rqf", "--ignore-unmatch", ".", cwd=work)
        if version != "master":
            fill(work, version)
        else:
            (work / "README").write_text("master")
        git("add", "-A", cwd=work)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", version, cwd=work)
    git("clone", "-q", "--bare", str(work), str(bare))
    return bare


@pytest.fixture(scope="session")
def remotes(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("remotes")
    return (
        make_remote(root / "odoo", community_files),
        make_remote(root / "enterprise", enterprise_files, ("17.0", "19.0")),
    )


class FakeGithub:
    """GitHub as the runtime sees it; `known` is whether the key was added there."""

    def __init__(self, known: bool = False, enterprise: bool = True) -> None:
        self.known = known
        self.enterprise = enterprise

    def key(self) -> GithubKey:
        return GithubKey(
            public_key="ssh-ed25519 AAAA test", add_url="https://github.com/settings/ssh/new"
        )

    def access(self) -> GithubAccess:
        return GithubAccess(community=self.known, enterprise=self.known and self.enterprise)

    def git_environment(self) -> dict[str, str]:
        return {"GIT_TERMINAL_PROMPT": "0"}


@dataclass
class Env:
    dir: Path
    engine: FakeEngine
    runtime: Runtime

    def runtime_with(self, **changes) -> Runtime:  # type: ignore[no-untyped-def]
        options = {
            "engine": self.engine,
            "github": self.runtime.github,
            "downloads_dir": self.dir / "odoo-versions",
            "odoo_git_url": self.runtime.odoo_git_url,
            "enterprise_git_url": self.runtime.enterprise_git_url,
            "network_timeout": 5.0,
        } | changes
        return Runtime(self.dir / "runtime", **options)


@pytest.fixture(autouse=True)
def unpublished_images(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests start without published images; those about publishing set one."""
    monkeypatch.setattr(images, "RUNTIME_IMAGE_REPOSITORY", "")


@pytest.fixture
def env(tmp_path: Path, remotes: tuple[Path, Path]) -> Env:
    engine = FakeEngine(images={runtime_image(v) for v in ("17.0", "19.0")})
    github = FakeGithub()
    runtime = Runtime(
        tmp_path / "runtime",
        engine=engine,
        github=github,
        downloads_dir=tmp_path / "odoo-versions",
        odoo_git_url=str(remotes[0]),
        enterprise_git_url=str(remotes[1]),
        network_timeout=5.0,
    )
    yield Env(tmp_path, engine, runtime)
    runtime.stop_all()
