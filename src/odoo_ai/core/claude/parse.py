"""Maps one line of `claude --output-format stream-json` to chat events."""

import json
from collections.abc import Callable
from typing import Any

from odoo_ai.core.assistant import finished
from odoo_ai.core.events import (
    ChatEvent,
    PlanUsage,
    PlanWindow,
    TextDelta,
    ToolFinished,
    ToolStarted,
    Usage,
)


def parse_line(line: str) -> list[ChatEvent]:
    """Lines that are not JSON or carry nothing the UI shows (hooks, status, full-message
    echoes of text) yield no events."""
    try:
        v = json.loads(line)
    except ValueError:
        return []
    if not isinstance(v, dict):
        return []
    handle = _HANDLERS.get(v.get("type"))  # type: ignore[arg-type]
    return handle(v) if handle else []


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _blocks(v: dict[str, Any]) -> list[dict[str, Any]]:
    content = _obj(v.get("message")).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _text_delta(event: dict[str, Any]) -> list[ChatEvent]:
    delta = _obj(event.get("delta"))
    if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
        return [TextDelta(text=_str(delta.get("text")))]
    return []


def _tool_started(block: dict[str, Any]) -> ToolStarted:
    return ToolStarted(
        id=_str(block.get("id")), name=_str(block.get("name")), input=block.get("input")
    )


def _tool_finished(block: dict[str, Any]) -> ToolFinished:
    return ToolFinished(id=_str(block.get("tool_use_id")), is_error=block.get("is_error") is True)


def _plan_window(window: Any) -> PlanWindow | None:
    window = _obj(window)
    used, resets = window.get("utilization"), _int(window.get("resetsAt"))
    if not isinstance(used, int | float) or isinstance(used, bool) or resets is None:
        return None
    return PlanWindow(utilization=float(used), resets_at=resets)


def _plan_usage(v: dict[str, Any]) -> list[ChatEvent]:
    windows = _obj(_obj(v.get("rate_limit_info")).get("unifiedWindows"))
    five_hour, seven_day = (
        _plan_window(windows.get("five_hour")),
        _plan_window(windows.get("seven_day")),
    )
    if five_hour is None and seven_day is None:
        return []
    return [PlanUsage(five_hour=five_hour, seven_day=seven_day)]


def _usage(v: dict[str, Any]) -> list[ChatEvent]:
    """Input counts include cache tokens."""
    u = v.get("usage")
    if not isinstance(u, dict):
        return []

    def n(key: str) -> int:
        return _int(u.get(key)) or 0

    return [
        Usage(
            input_tokens=n("input_tokens")
            + n("cache_read_input_tokens")
            + n("cache_creation_input_tokens"),
            output_tokens=n("output_tokens"),
        )
    ]


def _finished(v: dict[str, Any]) -> ChatEvent:
    is_error = v.get("is_error") is True or v.get("subtype") != "success"
    result, subtype = v.get("result"), v.get("subtype")
    message = result if isinstance(result, str) and result else None
    if message is None and isinstance(subtype, str):
        message = subtype
    return finished(is_error, message)


_HANDLERS: dict[str, Callable[[dict[str, Any]], list[ChatEvent]]] = {
    "stream_event": lambda v: _text_delta(_obj(v.get("event"))),
    "assistant": lambda v: [_tool_started(b) for b in _blocks(v) if b.get("type") == "tool_use"],
    "user": lambda v: [_tool_finished(b) for b in _blocks(v) if b.get("type") == "tool_result"],
    "rate_limit_event": _plan_usage,
    "result": lambda v: [*_usage(v), _finished(v)],
}
