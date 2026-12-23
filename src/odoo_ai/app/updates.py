"""New versions of the app, published as GitHub releases of its private repository.

The repository is private, so both the check and the download go through the
GitHub API with the user's own GitHub sign-in.
"""

import os
import subprocess
import sys
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

REPOSITORY = "sudnu-odoo/odoo-ai-desktop"
PACKAGE_SUFFIX = "_amd64.deb"
TIMEOUT = httpx.Timeout(20.0, read=300.0)


class UpdateError(Exception):
    """Shown to the user as is."""


class Release(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    version: str
    notes: str
    deb_url: str


@dataclass(frozen=True)
class _Package:
    release: Release
    api_url: str


def current_version() -> str:
    try:
        return version("odoo-ai-desktop")
    except PackageNotFoundError:
        return "0.0.0"


def is_newer(candidate: str, current: str) -> bool:
    return _numbers(candidate) > _numbers(current)


def is_release_asset(api_url: str) -> bool:
    prefix = f"https://api.github.com/repos/{REPOSITORY}/releases/assets/"
    rest = api_url.removeprefix(prefix)
    return rest != api_url and rest.isdigit()


def check(token: str | None) -> Release | None:
    if not token:
        return None
    package = _package(_fetch(f"repos/{REPOSITORY}/releases/latest", token), current_version())
    return package.release if package else None


def install(release_version: str, token: str | None, download_dir: Path) -> None:
    """Download and install the release, then restart the app on it. Never returns on success."""
    if not token:
        raise UpdateError("Sign in to GitHub to update the app.")
    tag = release_version.removeprefix("v")
    package = _package(_fetch(f"repos/{REPOSITORY}/releases/tags/v{tag}", token), current_version())
    if package is None:
        raise UpdateError("This release is not a newer version with a package.")
    if not is_release_asset(package.api_url):
        raise UpdateError("The update package is not a GitHub release of this app.")
    download_dir.mkdir(parents=True, exist_ok=True)
    path = download_dir / f"odoo-ai-desktop_{package.release.version}{PACKAGE_SUFFIX}"
    _download(package.api_url, token, path)
    try:
        _install_package(path)
    finally:
        path.unlink(missing_ok=True)
    os.execv(sys.argv[0], sys.argv)


def _package(release: dict, current: str) -> _Package | None:
    found_version = str(release.get("tag_name", "")).removeprefix("v")
    if not is_newer(found_version, current):
        return None
    asset = next(
        (a for a in release.get("assets", []) if a.get("name", "").endswith(PACKAGE_SUFFIX)),
        None,
    )
    if asset is None:
        return None
    return _Package(
        release=Release(
            version=found_version,
            notes=(release.get("body") or "").strip(),
            deb_url=asset["browser_download_url"],
        ),
        api_url=asset["url"],
    )


def _fetch(path: str, token: str) -> dict:
    try:
        response = httpx.get(
            f"https://api.github.com/{path}", headers=_headers(token), timeout=TIMEOUT
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise UpdateError(f"Could not check for updates: {error}") from error
    return response.json()


def _download(api_url: str, token: str, path: Path) -> None:
    headers = _headers(token) | {"Accept": "application/octet-stream"}
    try:
        with (
            httpx.stream(
                "GET", api_url, headers=headers, timeout=TIMEOUT, follow_redirects=True
            ) as response,
            path.open("wb") as file,
        ):
            response.raise_for_status()
            for chunk in response.iter_bytes():
                file.write(chunk)
    except httpx.HTTPError as error:
        raise UpdateError(f"The download failed: {error}") from error


def _install_package(path: Path) -> None:
    try:
        result = subprocess.run(
            ["pkexec", "apt-get", "install", "-y", "--allow-downgrades", str(path)],
            check=False,
        )
    except FileNotFoundError as error:
        raise UpdateError("The password window (pkexec) is not available.") from error
    if result.returncode != 0:
        raise UpdateError(
            "The update was not installed (the password was not given, or it failed)."
        )


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "User-Agent": f"OdooAIDesktop/{current_version()}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _numbers(text: str) -> list[int]:
    return [int("".join(c for c in part if c.isdigit()) or 0) for part in text.split(".")]
