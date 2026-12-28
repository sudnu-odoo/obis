"""Checking for and installing new versions of the app."""

from obis import paths
from obis.app import updates
from obis.app.context import AppContext
from obis.app.registry import command


@command()
def app_version(ctx: AppContext) -> str:
    return updates.current_version()


@command()
def check_update(ctx: AppContext) -> updates.Release | None:
    return updates.check()


@command()
def install_update(ctx: AppContext, version: str) -> None:
    updates.install(version, paths.cache_dir() / "updates")
