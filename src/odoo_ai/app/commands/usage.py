"""How much of each AI service's plan is used, for the status bar."""

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command
from odoo_ai.core.usage import ProviderUsage


@command()
def ai_usage(ctx: AppContext, force: bool) -> list[ProviderUsage]:
    """`force` skips the one-minute reuse of the last answer (the refresh button)."""
    return ctx.assistants.usage(force)
