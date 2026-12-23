"""How much of each AI service's plan is used, for the status bar."""

from obis.app.context import AppContext
from obis.app.registry import command
from obis.core.usage import ProviderUsage


@command()
def ai_usage(ctx: AppContext, force: bool) -> list[ProviderUsage]:
    """`force` skips the one-minute reuse of the last answer (the refresh button)."""
    return ctx.assistants.usage(force)
