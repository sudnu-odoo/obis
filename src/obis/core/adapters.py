"""The AI providers the app can drive, one adapter each (see `ProviderAdapter`)."""

from obis.core.antigravity import AntigravityAdapter
from obis.core.assistant import ProviderAdapter
from obis.core.claude import ClaudeAdapter
from obis.core.codex import CodexAdapter
from obis.core.providers import Provider

_ADAPTERS: dict[Provider, ProviderAdapter] = {
    Provider.CLAUDE: ClaudeAdapter(),
    Provider.ANTIGRAVITY: AntigravityAdapter(),
    Provider.CODEX: CodexAdapter(),
}


def adapter(provider: Provider) -> ProviderAdapter:
    return _ADAPTERS[provider]
