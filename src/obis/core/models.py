"""The models each provider offers, shown in the chat's model picker. Kept small and
curated: the few models a business user should choose between, default first."""

from collections.abc import Callable, Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, model_serializer
from pydantic.alias_generators import to_camel

from obis.core.providers import ALL_PROVIDERS, Provider


class Effort(StrEnum):
    """Reasoning effort levels, lowest first."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"

    @classmethod
    def parse_lenient(cls, text: str) -> "Effort | None":
        """An unknown level (e.g. remembered by an older app version) is left out."""
        try:
            return cls(text)
        except ValueError:
            return None


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    label: str
    provider: str
    effort: Effort | None = None
    """The effort the model's id fixes: no other can be chosen with it."""
    locked: bool = False
    """The provider is not logged in, so the model cannot be chosen yet."""
    needs_update: bool = False
    """The installed CLI is too old for this model: shown, but cannot be chosen."""
    supported_efforts: list[Effort] | None = None
    """The installed model's effort choices; None leaves the provider's usual choices."""

    @model_serializer(mode="wrap")
    def _omit_defaults(self, handler: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
        data = handler(self)
        for key in (
            "effort",
            "needsUpdate",
            "needs_update",
        ):
            if key in data and not data[key]:
                del data[key]
        for key in ("supportedEfforts", "supported_efforts"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


_CATALOG: dict[Provider, tuple[tuple[str, str, Effort | None], ...]] = {
    Provider.CODEX: (("gpt-6.2-sol", "GPT-6.2 Sol", None),),
    # Used when Claude Code cannot list its own (see `claude.catalog`): its aliases,
    # named after the models they stand for today.
    Provider.CLAUDE: (
        ("sonnet", "Sonnet 5.5", None),
        ("opus", "Opus 5.5", None),
        ("fable", "Fable 5.2", None),
        ("haiku", "Haiku 5.5", None),
    ),
    Provider.ANTIGRAVITY: (
        ("gemini-3.8-flash-medium", "Gemini 3.8 Flash (Medium)", Effort.MEDIUM),
        ("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)", Effort.HIGH),
        ("gemini-3.8-flash-low", "Gemini 3.8 Flash (Low)", Effort.LOW),
        ("claude-sonnet-4-6", "Claude Sonnet 4.6 (Thinking)", None),
        ("claude-opus-4-6-thinking", "Claude Opus 4.6 (Thinking)", None),
        ("gpt-oss-120b-medium", "GPT-OSS 120B (Medium)", Effort.MEDIUM),
    ),
}

_CLAUDE_ALIASES = frozenset({"default", "sonnet", "opus", "haiku", "fable", "opusplan", "best"})
_CLAUDE_ID_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-.[]")


def models(provider: Provider) -> list[Model]:
    """Models for a provider, default first. Antigravity ids are those of `agy models`."""
    listed = [
        Model(id=id, label=label, provider=provider.display_name, effort=effort)
        for id, label, effort in _CATALOG[provider]
    ]
    if provider is Provider.CODEX:
        for model in listed:
            model.supported_efforts = list(Effort)
    return listed


def all_models(
    available: Callable[[Provider], bool],
    claude: list[Model] | None,
    catalogs: Mapping[Provider, list[Model]] | None = None,
) -> list[Model]:
    """The models of every provider for one picker; those of providers not `available`
    are locked. `claude` is what the installed Claude Code lists, when it could say."""
    listed: list[Model] = []
    for provider in ALL_PROVIDERS:
        own = claude if provider is Provider.CLAUDE and claude is not None else models(provider)
        if catalogs and provider in catalogs:
            own = catalogs[provider]
        locked = not available(provider)
        listed.extend(m.model_copy(update={"locked": locked}) for m in own)
    return listed


def session_provider(
    own: Provider, started: bool, chosen: Provider | None, fallback: Provider
) -> Provider:
    """The chosen model's provider answers. Without one, a started session keeps its
    provider and a new one takes `fallback`."""
    if chosen is not None:
        return chosen
    return own if started else fallback


def provider_of(id: str) -> Provider | None:
    # Antigravity's own list first: some of its ids also look like Claude Code ones.
    for provider in (Provider.ANTIGRAVITY, Provider.CODEX, Provider.CLAUDE):
        if is_valid(provider, id):
            return provider
    return None


def default_model(provider: Provider) -> str:
    if provider is Provider.CLAUDE:
        # The app's choice, whatever order the CLI lists its models in.
        return "sonnet"
    return _CATALOG[provider][0][0]


def built_in_effort(id: str) -> Effort | None:
    for entries in _CATALOG.values():
        for model_id, _, effort in entries:
            if model_id == id:
                return effort
    return None


def is_valid(provider: Provider, id: str) -> bool:
    """Guards against a stale choice after the user switched provider."""
    if provider is Provider.ANTIGRAVITY:
        return any(entry[0] == id for entry in _CATALOG[provider]) or (
            id.startswith("gemini-") and set(id) <= _CLAUDE_ID_CHARS
        )
    if provider is Provider.CODEX:
        return id.startswith(("gpt-", "codex-", "o1", "o3", "o4")) and set(id) <= _CLAUDE_ID_CHARS
    # The CLI lists more than the app knows (and newer ones after an update): any of
    # its aliases or full model ids goes through.
    return id in _CLAUDE_ALIASES or (
        id.startswith("claude-")
        and not is_valid(Provider.ANTIGRAVITY, id)
        and set(id) <= _CLAUDE_ID_CHARS
    )
