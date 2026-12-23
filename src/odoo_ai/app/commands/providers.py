"""The AI assistants on this computer: readiness, models and login."""

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command
from odoo_ai.core.models import Model
from odoo_ai.core.providers import Provider, ProviderStatus


@command()
def list_models(ctx: AppContext) -> list[Model]:
    """A provider that is not ready is listed with its models locked."""
    return ctx.assistants.list_models()


@command()
def provider_status(ctx: AppContext) -> list[ProviderStatus]:
    return ctx.assistants.statuses()


@command()
def login_provider(ctx: AppContext, provider: Provider) -> None:
    """Opens the login in a terminal window; the UI checks again when the person returns."""
    ctx.assistants.login(provider)
