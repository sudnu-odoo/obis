"""The AI providers the app can drive, one adapter each (see `ProviderAdapter`)."""

from odoo_ai.core.antigravity import AntigravityAdapter
from odoo_ai.core.assistant import ProviderAdapter
from odoo_ai.core.claude import ClaudeAdapter
from odoo_ai.core.providers import Provider

_ADAPTERS: dict[Provider, ProviderAdapter] = {
    Provider.CLAUDE: ClaudeAdapter(),
    Provider.ANTIGRAVITY: AntigravityAdapter(),
}


def adapter(provider: Provider) -> ProviderAdapter:
    return _ADAPTERS[provider]
