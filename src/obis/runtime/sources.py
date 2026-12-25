"""The Odoo source of each version, Community and Enterprise:

```text
sources/repos/odoo, sources/repos/enterprise   one shared repository per edition,
                                               holding only the latest commit of
                                               each version used (no history)
<downloads>/<version>/odoo, .../enterprise     a worktree per version
sources/<version>/odoo, .../enterprise         a link to the version's folder
```

Everything is downloaded over HTTPS with the person's GitHub sign-in. Without access
the download fails with `NoAccess`, shown as "not available yet", never as a crash.
A folder the person already has can be used instead; the app never changes it.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, Field

from obis.runtime.errors import GithubTimeout, NoAccess, OdooError
from obis.runtime.github import ENTERPRISE_SSH_URL
from obis.runtime.models import CamelModel
from obis.runtime.ready_copies import ReadyCopies
from obis.runtime.state import now_ms, tail
from obis.runtime.version import OdooVersion, release_branch, validate_version

if TYPE_CHECKING:
    from obis.runtime.runtime import Runtime

ODOO_GIT_URL = "https://github.com/odoo/odoo.git"
ENTERPRISE_GIT_URL = ENTERPRISE_SSH_URL
# The oldest series with a published runtime image (see .github/workflows/runtime-images.yml).
OLDEST_MAJOR = 16
"""Oldest major version the app offers."""
SIZE_FRESH_SECONDS = 600.0

_REFUSALS = (
    "Permission denied (publickey",
    "Could not read from remote repository",
    "Repository not found",
    "Authentication failed for",
    "could not read Username",
)


class Edition(StrEnum):
    COMMUNITY = "community"
    ENTERPRISE = "enterprise"

    def dir_name(self) -> str:
        return "odoo" if self is Edition.COMMUNITY else "enterprise"

    def is_source(self, folder: Path) -> bool:
        if self is Edition.COMMUNITY:
            return (folder / "odoo-bin").is_file()
        return (folder / "web_enterprise").is_dir()

    def stamp_name(self) -> str:
        """Fixed on disk: existing downloads are recognised by it."""
        return f".updated-{self.value}"


class SourceMissing(BaseModel):
    state: Literal["missing"] = "missing"


class SourceReady(BaseModel):
    state: Literal["ready"] = "ready"
    linked: bool
    """A folder the person already had, used where it is."""


SourceState = Annotated[SourceMissing | SourceReady, Field(discriminator="state")]
MISSING = SourceMissing()


class FoundSource(CamelModel):
    version: str
    community: Path
    enterprise: Path | None


class BrokenSource(CamelModel):
    """A folder the app used for a version that is no longer there."""

    version: str
    edition: Edition
    path: Path


class VersionInfo(CamelModel):
    version: str
    community: SourceState
    enterprise: SourceState
    updated: int
    """Unix time in milliseconds of the last update (0 when unknown)."""
    size_bytes: int
    community_path: Path | None
    enterprise_path: Path | None
    python_ready: bool
    """The version's Odoo engine is on this computer."""


def release_version(release_py: str) -> str | None:
    """`version_info = (19, 0, …)` -> "19.0", `('saas~18', 2, …)` -> "saas-18.2"."""
    line = next((x for x in release_py.splitlines() if x.lstrip().startswith("version_info")), None)
    if line is None or "(" not in line:
        return None
    parts = [p.strip().strip("'\"") for p in line.split("(", 1)[1].split(",")]
    if len(parts) < 2:
        return None
    return f"{parts[0].replace('saas~', 'saas-')}.{parts[1]}"


def clone_percent(line: str) -> int | None:
    """Overall percentage from one line of git's progress: receiving is most of the work."""
    for label, start, share in (("Receiving objects:", 0, 90), ("Resolving deltas:", 90, 10)):
        if label in line:
            match = re.match(r"\s*(\d+)%", line.split(label, 1)[1])
            return start + int(match[1]) * share // 100 if match else None
    return None


def refused(log: str) -> bool:
    """GitHub refused the account, never a local failure that says "denied"."""
    return any(marker in log for marker in _REFUSALS)


def dir_size(path: Path) -> int:
    if path.is_symlink():
        return 0
    if not path.is_dir():
        return path.stat().st_size if path.exists() else 0
    return sum(dir_size(child) for child in path.iterdir())


class Sources:
    """The source part of `Runtime`."""

    def source_path(self: Runtime, version: str, edition: Edition) -> Path:
        return self.root / "sources" / version / edition.dir_name()

    def source_dir(self: Runtime, version: str) -> Path:
        return self.source_path(version, Edition.COMMUNITY)

    def source_state(self: Runtime, version: str, edition: Edition) -> SourceMissing | SourceReady:
        path = self.source_path(version, edition)
        if not edition.is_source(path):
            return MISSING
        return SourceReady(linked=path.is_symlink() and not self._stamp(version, edition).exists())

    def real_source_path(self: Runtime, version: str, edition: Edition) -> Path | None:
        if self.source_state(version, edition) == MISSING:
            return None
        path = self.source_path(version, edition)
        return path.readlink() if path.is_symlink() else path

    def enterprise_dir(self: Runtime, version: str) -> Path | None:
        if version in self.enterprise:
            return self.enterprise[version]
        if isinstance(self.source_state(version, Edition.ENTERPRISE), SourceReady):
            return self.source_path(version, Edition.ENTERPRISE)
        return None

    def enterprise_available(self: Runtime, version: str) -> bool:
        return self.enterprise_dir(version) is not None

    def source_dirs(self: Runtime) -> list[Path]:
        """Source folders already downloaded, as real folders, for the assistant to read."""
        dirs: list[Path] = []
        for version in self._version_folders():
            if self.source_state(version, Edition.COMMUNITY) == MISSING:
                continue
            dirs.append(self.source_dir(version).resolve())
            if enterprise := self.enterprise_dir(version):
                dirs.append(enterprise.resolve())
        return sorted(dirs)

    def source_dirs_for(self: Runtime, version: str) -> list[Path]:
        """The source of one version, as real folders: what the AI reads for a session."""
        return [
            self.source_path(version, edition).resolve()
            for edition in Edition
            if isinstance(self.source_state(version, edition), SourceReady)
        ]

    def ensure_source(self: Runtime, version: str) -> Path:
        self.download_source(version, Edition.COMMUNITY, lambda _: None)
        return self.source_dir(version)

    def download_source(
        self: Runtime, version: str, edition: Edition, on_progress: Callable[[int], None]
    ) -> None:
        """The latest commit of the version's branch into the edition's shared
        repository, then a worktree for it; reports 0..=100."""
        validate_version(version)
        if isinstance(self.source_state(version, edition), SourceReady):
            on_progress(100)
            return
        repo = self._repo_dir(edition)
        if not repo.is_dir():
            repo.mkdir(parents=True)
            self._git_quiet(["init", "--bare", "-q", str(repo)])
        refspec = f"+refs/heads/{version}:refs/heads/{version}"
        self._git_with_progress(
            [
                "-C",
                str(repo),
                "fetch",
                "--progress",
                "--depth",
                "1",
                self._git_url(edition),
                refspec,
            ],
            edition,
            on_progress,
        )
        target = self._download_path(version, edition)
        self._clear_download(target)
        link = self.source_path(version, edition)
        if link.is_symlink():
            link.unlink()
        elif link.exists():
            shutil.rmtree(link, ignore_errors=True)
        self._git_quiet(["-C", str(repo), "worktree", "prune"], check=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._git_quiet(
            [
                "-C",
                str(repo),
                "worktree",
                "add",
                "--detach",
                "--force",
                str(target),
                f"refs/heads/{version}",
            ]
        )
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        self._stamp(version, edition).write_text(str(now_ms()))
        self.forget_size(version)
        on_progress(100)

    def available_versions(self: Runtime) -> list[str]:
        """The versions Odoo publishes (17.0 and newer, stable and SaaS), newest first."""
        try:
            out = self._git_timed(["ls-remote", "--heads", self._git_url(Edition.COMMUNITY)])
        except OdooError as error:
            raise OdooError(
                f"Could not get the list of Odoo versions from GitHub: {error}"
            ) from error
        found = {
            v
            for line in out.splitlines()
            if len(cols := line.split()) > 1
            and (v := release_branch(cols[1].removeprefix("refs/heads/")))
            and v.major >= OLDEST_MAJOR
        }
        return [str(v) for v in sorted(found, reverse=True)]

    def latest_saas(self: Runtime) -> str:
        for version in self.available_versions():
            if OdooVersion.parse(version).saas:
                return version
        raise OdooError("Odoo publishes no SaaS version right now.")

    def update_if_stale(self: Runtime, version: str, max_age_seconds: float) -> bool:
        """Update the version's downloads older than `max_age_seconds`, never while it
        runs and never a folder the person linked. Returns whether anything changed."""
        validate_version(version)
        if self.version_running(version):
            return False
        updated = False
        for edition in Edition:
            if self.source_state(version, edition) != SourceReady(linked=False):
                continue
            if now_ms() - self._stamp_time(version, edition) < max_age_seconds * 1000:
                continue
            path = str(self.source_path(version, edition))
            self._git_with_progress(
                ["-C", path, "fetch", "--depth", "1", self._git_url(edition), version],
                edition,
                lambda _: None,
            )
            self._git_quiet(["-C", path, "reset", "--hard", "-q", "FETCH_HEAD"])
            self._stamp(version, edition).write_text(str(now_ms()))
            self.forget_size(version)
            updated = True
        return updated

    def update_stale_versions(self: Runtime, max_age_seconds: float) -> list[tuple[str, Exception]]:
        failures: list[tuple[str, Exception]] = []
        for info in self.downloaded_versions():
            try:
                self.update_if_stale(info.version, max_age_seconds)
            except (OdooError, OSError) as error:
                failures.append((info.version, error))
        return failures

    def source_at(self: Runtime, folder: Path) -> FoundSource | None:
        """The source in a picked folder: one holding `odoo` (and `enterprise`), or the
        `odoo` checkout itself (Enterprise next to it)."""
        if Edition.COMMUNITY.is_source(folder / "odoo"):
            community, enterprise = folder / "odoo", folder / "enterprise"
        elif Edition.COMMUNITY.is_source(folder):
            community, enterprise = folder, folder.parent / "enterprise"
        else:
            return None
        try:
            version = release_version((community / "odoo" / "release.py").read_text())
        except OSError:
            return None
        if version is None:
            return None
        found_enterprise = enterprise if Edition.ENTERPRISE.is_source(enterprise) else None
        return FoundSource(version=version, community=community, enterprise=found_enterprise)

    def find_sources(self: Runtime, home: Path) -> list[FoundSource]:
        """Folders are no longer searched for: people pick one in Advanced settings."""
        return []

    def use_found_sources(self: Runtime, home: Path) -> list[str]:
        return []

    def unused_sources(self: Runtime, home: Path) -> list[FoundSource]:
        return []

    def use_source_at(self: Runtime, folder: Path) -> str:
        found = self.source_at(folder)
        if found is None:
            raise OdooError(
                f"{folder} has no Odoo source: pick the folder with odoo-bin, "
                "or the one holding the odoo folder."
            )
        self.use_folder(found.version, Edition.COMMUNITY, found.community)
        if found.enterprise:
            self.use_folder(found.version, Edition.ENTERPRISE, found.enterprise)
        return found.version

    def use_folder(self: Runtime, version: str, edition: Edition, folder: Path) -> None:
        validate_version(version)
        _check_folder(version, edition, folder)
        target = self.source_path(version, edition)
        if target.is_symlink():
            target.unlink()
        elif target.exists():
            raise OdooError(
                f"Odoo {version} is already downloaded in the app; it does not need another folder."
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        self.forget_size(version)
        target.symlink_to(folder)

    def broken_sources(self: Runtime) -> list[BrokenSource]:
        broken = [
            BrokenSource(version=version, edition=edition, path=link.readlink())
            for version in self._version_folders()
            for edition in Edition
            if (link := self.source_path(version, edition)).is_symlink() and not link.exists()
        ]
        return sorted(broken, key=lambda b: (b.version, list(Edition).index(b.edition)))

    def forget_source(self: Runtime, version: str, edition: Edition) -> None:
        validate_version(version)
        link = self.source_path(version, edition)
        if link.is_symlink():
            link.unlink()
        self._stamp(version, edition).unlink(missing_ok=True)
        _remove_if_empty(self.root / "sources" / version)
        self.forget_size(version)

    def ready_versions(self: Runtime) -> list[str]:
        return [v.version for v in self.downloaded_versions() if v.community != MISSING]

    def download_and_prepare(
        self: Runtime,
        version: str,
        edition: Edition,
        progress: Callable[[int | None], None],
    ) -> None:
        """Download an edition; after Community, get its Odoo engine and start the
        database server too, so the first spec is fast. `progress` gets 0..=100, then
        `None` while preparing."""
        self.download_source(version, edition, progress)
        if edition is Edition.COMMUNITY:
            progress(None)
            self.ensure_image(version)
            self.engine.ensure_postgres()

    def downloaded_versions(self: Runtime) -> list[VersionInfo]:
        infos = [
            self._version_info(version)
            for version in self._version_folders()
            if self.source_state(version, Edition.COMMUNITY) != MISSING
            or self.source_state(version, Edition.ENTERPRISE) != MISSING
        ]
        return sorted(infos, key=lambda v: OdooVersion.parse(v.version), reverse=True)

    def remove_version(self: Runtime, version: str) -> None:
        """Remove a version's downloads (databases stay). A linked folder is only unlinked."""
        validate_version(version)
        if self.version_running(version):
            raise OdooError(f"Odoo {version} is running: stop its databases first.")
        for edition in Edition:
            self._remove_edition(version, edition)
        with contextlib.suppress(OdooError), self.setup_lock(version):
            ReadyCopies(self).forget_version(version)
        _remove_if_empty(self.root / "sources" / version)
        self.forget_size(version)

    def github_access(self: Runtime):  # type: ignore[no-untyped-def]
        return self.github.access()

    def forget_size(self: Runtime, version: str) -> None:
        with self._sizes_lock:
            self._sizes.pop(version, None)

    def _version_info(self: Runtime, version: str) -> VersionInfo:
        community = self.source_state(version, Edition.COMMUNITY)
        enterprise = self.source_state(version, Edition.ENTERPRISE)
        community_path = self.real_source_path(version, Edition.COMMUNITY)
        enterprise_path = self.real_source_path(version, Edition.ENTERPRISE)

        def own(path: Path | None, state: SourceMissing | SourceReady) -> int:
            return dir_size(path) if path and state == SourceReady(linked=False) else 0

        size = self._remembered_size(
            version, lambda: own(community_path, community) + own(enterprise_path, enterprise)
        )
        return VersionInfo(
            version=version,
            community=community,
            enterprise=enterprise,
            updated=self.source_updated_at(version),
            size_bytes=size,
            community_path=community_path,
            enterprise_path=enterprise_path,
            python_ready=self.python_ready(version),
        )

    def _remove_edition(self: Runtime, version: str, edition: Edition) -> None:
        path = self.source_path(version, edition)
        repo = str(self._repo_dir(edition))
        if path.is_symlink() and self._stamp(version, edition).exists():
            real = path.readlink()
            self._git_quiet(["-C", repo, "worktree", "remove", "--force", str(real)], check=False)
            shutil.rmtree(real, ignore_errors=True)
            path.unlink()
            _remove_if_empty(real.parent)
        elif path.is_symlink():
            path.unlink()
        elif path.exists():
            self._git_quiet(["-C", repo, "worktree", "remove", "--force", str(path)], check=False)
            shutil.rmtree(path, ignore_errors=True)
        self._stamp(version, edition).unlink(missing_ok=True)

    def _remembered_size(self: Runtime, version: str, measure: Callable[[], int]) -> int:
        """Measured again at most every 10 minutes or after the files changed."""
        with self._sizes_lock:
            known = self._sizes.get(version)
        if known and time.monotonic() - known[1] < SIZE_FRESH_SECONDS:
            return known[0]
        size = measure()
        with self._sizes_lock:
            self._sizes[version] = (size, time.monotonic())
        return size

    def _version_folders(self: Runtime) -> list[str]:
        folder = self.root / "sources"
        if not folder.is_dir():
            return []
        return sorted(p.name for p in folder.iterdir() if _is_version(p.name))

    def _stamp(self: Runtime, version: str, edition: Edition) -> Path:
        return self.root / "sources" / version / edition.stamp_name()

    def source_updated_at(self: Runtime, version: str) -> int:
        """When the version's downloads were last brought up to date; 0 for own folders."""
        return max(self._stamp_time(version, edition) for edition in Edition)

    def _stamp_time(self: Runtime, version: str, edition: Edition) -> int:
        try:
            return int(self._stamp(version, edition).read_text().strip())
        except (OSError, ValueError):
            return 0

    def _download_path(self: Runtime, version: str, edition: Edition) -> Path:
        return self.downloads_dir / version / edition.dir_name()

    def _repo_dir(self: Runtime, edition: Edition) -> Path:
        return self.root / "sources" / "repos" / edition.dir_name()

    def _git_url(self: Runtime, edition: Edition) -> str:
        return self.odoo_git_url if edition is Edition.COMMUNITY else self.enterprise_git_url

    def _clear_download(self: Runtime, target: Path) -> None:
        """A worktree left half-made by a stopped download is replaced, never a folder
        the person made there."""
        if not target.exists():
            return
        ours = (target / ".git").is_file() or not any(target.iterdir())
        if not ours:
            raise OdooError(
                f"{target} already exists and is not an Odoo download: move it away first."
            )
        shutil.rmtree(target, ignore_errors=True)

    def _git_env(self: Runtime) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return env | self.github.git_environment()

    def _git_quiet(self: Runtime, args: list[str], check: bool = True) -> str:
        done = subprocess.run(
            ["git", *args],
            env=self._git_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        text = done.stdout + done.stderr
        if check and done.returncode != 0:
            raise OdooError(f"Could not prepare the Odoo source:\n{tail(text)}")
        return text

    def _git_timed(self: Runtime, args: list[str]) -> str:
        """Gives up after the network time limit: listing never waits on a slow GitHub."""
        try:
            done = subprocess.run(
                ["git", *args],
                env=self._git_env(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=self.network_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise GithubTimeout(self.network_timeout) from error
        if done.returncode != 0:
            raise OdooError(f"git failed:\n{tail(done.stdout + done.stderr)}")
        return done.stdout

    def _git_with_progress(
        self: Runtime, args: list[str], edition: Edition, on_progress: Callable[[int], None]
    ) -> None:
        child = subprocess.Popen(
            ["git", *args],
            env=self._git_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        assert child.stderr is not None
        log = _read_progress(child.stderr, on_progress)
        if child.wait() == 0:
            return
        if refused(log):
            if edition is Edition.ENTERPRISE:
                raise NoAccess()
            raise OdooError(
                "GitHub refused the download: "
                "connect your GitHub account in Settings > Odoo versions."
            )
        raise OdooError(f"Could not download the Odoo source:\n{tail(log)}")


def _read_progress(stream, on_progress: Callable[[int], None]) -> str:  # type: ignore[no-untyped-def]
    """git redraws its progress with \\r: each line may carry a new percentage."""
    log: list[str] = []
    line = ""
    last: int | None = None
    for chunk in iter(lambda: stream.read(4096), b""):
        for char in chunk.decode(errors="replace"):
            if char not in "\r\n":
                line += char
                continue
            percent = clone_percent(line)
            if percent is not None and percent != last:
                on_progress(percent)
                last = percent
            log.append(line)
            line = ""
    log.append(line)
    return "\n".join(log)


def _check_folder(version: str, edition: Edition, folder: Path) -> None:
    if edition is Edition.ENTERPRISE:
        if not edition.is_source(folder):
            raise OdooError(
                f"{folder} is not an Odoo Enterprise folder (it has no web_enterprise)."
            )
        return
    release = folder / "odoo" / "release.py"
    if not (edition.is_source(folder) and release.is_file()):
        raise OdooError(f"{folder} is not an Odoo source folder (it has no odoo-bin).")
    found = release_version(release.read_text())
    if found != version:
        raise OdooError(f"{folder} is Odoo {found or 'of an unknown version'}, not {version}.")


def _is_version(name: str) -> bool:
    try:
        validate_version(name)
    except OdooError:
        return False
    return True


def _remove_if_empty(folder: Path) -> None:
    with contextlib.suppress(OSError):
        folder.rmdir()
