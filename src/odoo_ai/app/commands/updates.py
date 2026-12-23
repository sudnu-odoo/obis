"""Checking for and installing new versions of the app."""

from odoo_ai import paths
from odoo_ai.app import updates
from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command


@command()
def check_update(ctx: AppContext) -> updates.Release | None:
    return updates.check(ctx.runtime.github_token())


@command()
def install_update(ctx: AppContext, version: str) -> None:
    updates.install(version, ctx.runtime.github_token(), paths.cache_dir() / "updates")
