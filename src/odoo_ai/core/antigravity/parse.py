"""Maps one line of `agy --output-format stream-json` to chat events."""

import json
from typing import Any

from odoo_ai.core.assistant import finished
from odoo_ai.core.events import (
    ChatEvent,
    Conversation,
    TextDelta,
    ToolFinished,
    ToolStarted,
    Usage,
)


def parse_line(line: str) -> list[ChatEvent]:
    """Lines that are not JSON or carry nothing the UI shows (user echoes, thinking,
    step bookkeeping) yield no events."""
    try:
        v = json.loads(line)
    except ValueError:
        return []
    if not isinstance(v, dict):
        return []
    match v.get("event"):
        case "init":
            return _conversation(v)
        case "step_update":
            return _step_update(_obj(v.get("step_update")))
        case "result":
            return _result(_obj(v.get("result")))
    return []


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _conversation(init: dict[str, Any]) -> list[ChatEvent]:
    id = init.get("conversation_id")
    return [Conversation(id=id)] if isinstance(id, str) and id else []


def _step_update(step: dict[str, Any]) -> list[ChatEvent]:
    match step.get("step_type"):
        case "agent_response":
            text = step.get("text_delta")
            return [TextDelta(text=text)] if isinstance(text, str) and text else []
        case "tool":
            return _tool(step)
    return []


def _tool(step: dict[str, Any]) -> list[ChatEvent]:
    """A tool step is ACTIVE while running and DONE when it returned. Steps have no id
    of their own, so conversation + step index identify the call."""
    index = _count(step.get("step_index"))
    if index is None:
        return []
    conversation = step.get("conversation_id")
    id = f"{conversation if isinstance(conversation, str) else ''}:{index}"
    match step.get("state"):
        case "ACTIVE":
            name, input = _tool_call(step)
            return [ToolStarted(id=id, name=name, input=input)]
        case "DONE" | "ERROR" as state:
            return [ToolFinished(id=id, is_error=state == "ERROR")]
    return []


def _tool_call(step: dict[str, Any]) -> tuple[str, Any]:
    params = _obj(step.get("tool_info")).get("parameters")
    server, tool = _obj(params).get("ServerName"), _obj(params).get("ToolName")
    # MCP tools all arrive as `call_mcp_tool`; show the real tool, named as Claude does.
    if isinstance(server, str) and isinstance(tool, str):
        return f"mcp__{server}__{tool}", _obj(params).get("Arguments")
    name = step.get("tool_name")
    return (name if isinstance(name, str) else "tool"), params


def _result(r: dict[str, Any]) -> list[ChatEvent]:
    events: list[ChatEvent] = []
    u = r.get("usage")
    if isinstance(u, dict):

        def n(key: str) -> int:
            return _count(u.get(key)) or 0

        events.append(
            Usage(
                input_tokens=n("input_tokens") + n("cache_read_tokens"),
                output_tokens=n("output_tokens"),
            )
        )
    error = r.get("error")
    events.append(finished(r.get("status") != "SUCCESS", error if isinstance(error, str) else None))
    return events
