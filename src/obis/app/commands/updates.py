"""Checking for and installing new versions of the app."""

from obis import paths
from obis.app import updates
from obis.app.context import AppContext
from obis.app.registry import command


@command()
def check_update(ctx: AppContext) -> updates.Release | None:
    return updates.check(ctx.runtime.github_token())


@command()
def install_update(ctx: AppContext, version: str) -> None:
    updates.install(version, ctx.runtime.github_token(), paths.cache_dir() / "updates")
