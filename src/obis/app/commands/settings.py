"""The person's settings."""

from obis.app.context import AppContext
from obis.app.registry import command
from obis.core.settings import Settings


@command()
def get_settings(ctx: AppContext) -> Settings:
    return ctx.settings.load()


@command()
def save_settings(ctx: AppContext, settings: Settings) -> None:
    ctx.settings.save(settings)
