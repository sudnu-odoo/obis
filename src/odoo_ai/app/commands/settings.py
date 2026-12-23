"""The person's settings."""

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command
from odoo_ai.core.settings import Settings


@command()
def get_settings(ctx: AppContext) -> Settings:
    return ctx.settings.load()


@command()
def save_settings(ctx: AppContext, settings: Settings) -> None:
    ctx.settings.save(settings)
