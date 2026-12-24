"""The commands the UI can call by name, with the names and arguments of the UI contract.

Arguments arrive in camelCase (``sessionId``) and are matched to the handler's
snake_case parameters. A parameter named ``ctx`` receives the application context.
Handlers may be plain functions (run in a worker thread) or coroutines. The feature
packages' own failures already speak to the person, so they reach the UI as
`CommandError`s without each command translating them.
"""

import asyncio
import inspect
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, get_type_hints

from pydantic import BaseModel, TypeAdapter, ValidationError

from obis.app.updates import UpdateError
from obis.core.assistants import AssistantError
from obis.core.claude.one_shot import OneShotError
from obis.core.turn import TurnError
from obis.runtime.errors import OdooError


class CommandError(Exception):
    """A failure whose message is shown to the user as is."""


_SHOWN_AS_IS = (OdooError, TurnError, AssistantError, OneShotError, UpdateError, ValueError)
_TECHNICAL = (ValidationError, json.JSONDecodeError, UnicodeError)
"""`ValueError`s raised by libraries, whose text is for developers."""


@dataclass(frozen=True)
class _Command:
    handler: Callable[..., Any]
    adapters: dict[str, TypeAdapter[Any]]
    wants_context: bool


_COMMANDS: dict[str, _Command] = {}


def command(name: str | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def register(handler: Callable[..., Any]) -> Callable[..., Any]:
        key = name or handler.__name__
        if key in _COMMANDS:
            raise ValueError(f"Command {key!r} is registered twice")
        hints = get_type_hints(handler)
        params = inspect.signature(handler).parameters
        _COMMANDS[key] = _Command(
            handler=handler,
            adapters={p: TypeAdapter(hints.get(p, Any)) for p in params if p != "ctx"},
            wants_context="ctx" in params,
        )
        return handler

    return register


def command_names() -> list[str]:
    return sorted(_COMMANDS)


async def dispatch(name: str, args: dict[str, Any], ctx: Any) -> Any:
    found = _COMMANDS.get(name)
    if found is None:
        raise CommandError(f"Unknown command: {name}")
    kwargs = _bind(found, args)
    if found.wants_context:
        kwargs["ctx"] = ctx
    try:
        if inspect.iscoroutinefunction(found.handler):
            result = await found.handler(**kwargs)
        else:
            result = await asyncio.to_thread(found.handler, **kwargs)
    except _TECHNICAL:
        raise
    except _SHOWN_AS_IS as error:
        raise CommandError(str(error)) from error
    return to_json(result)


def _bind(found: _Command, args: dict[str, Any]) -> dict[str, Any]:
    given = {_snake(k): v for k, v in args.items()}
    return {
        param: adapter.validate_python(given[param])
        for param, adapter in found.adapters.items()
        if param in given
    }


def to_json(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_unset=False)
    if isinstance(value, list | tuple):
        return [to_json(v) for v in value]
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    return value


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)([A-Z])", r"_\1", name).lower()
