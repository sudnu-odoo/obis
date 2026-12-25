"""Codex exec JSONL events, with snapshots reduced to new answer text only."""

import json
from typing import Any

from obis.core.events import (
    ChatEvent,
    Conversation,
    Finished,
    TextDelta,
    ToolFinished,
    ToolStarted,
    Usage,
    Warning,
)


class Parser:
    def __init__(self) -> None:
        self._text: dict[str, str] = {}
        self._started: set[str] = set()

    def __call__(self, line: str) -> list[ChatEvent]:
        try:
            event = json.loads(line)
        except ValueError:
            return []
        if not isinstance(event, dict):
            return []
        return self._event(event)

    def _event(self, event: dict[str, Any]) -> list[ChatEvent]:
        match event.get("type"):
            case "thread.started":
                id = event.get("thread_id")
                return [Conversation(id=id)] if isinstance(id, str) and id else []
            case "item.started" | "item.updated" | "item.completed" as kind:
                item = event.get("item")
                return self._item(item, kind) if isinstance(item, dict) else []
            case "turn.completed":
                usage = event.get("usage")
                result: list[ChatEvent] = []
                if isinstance(usage, dict):
                    result.append(
                        Usage(
                            input_tokens=_count(usage.get("input_tokens")),
                            output_tokens=_count(usage.get("output_tokens")),
                        )
                    )
                return [*result, Finished(is_error=False)]
            case "turn.failed":
                error = event.get("error")
                return [Finished(is_error=True, message=_message(error))]
            case "error":
                # Transport errors can be followed by a successful retry.
                return [Warning(message=_message(event))]
        return []

    def _item(self, item: dict[str, Any], kind: str) -> list[ChatEvent]:
        id = item.get("id")
        if not isinstance(id, str):
            return []
        type = item.get("type")
        if type == "agent_message":
            text = item.get("text")
            if not isinstance(text, str) or item.get("phase") == "analysis":
                return []
            previous = self._text.get(id, "")
            self._text[id] = text
            delta = text[len(previous) :] if text.startswith(previous) else text
            return [TextDelta(text=delta)] if delta else []
        if type == "error":
            return [Warning(message=_message(item))] if kind == "item.completed" else []
        tool = _tool(item)
        if tool is None:
            return []
        result: list[ChatEvent] = []
        if id not in self._started:
            self._started.add(id)
            result.append(ToolStarted(id=id, name=tool[0], input=tool[1]))
        if kind == "item.completed":
            result.append(
                ToolFinished(
                    id=id,
                    is_error=item.get("status") == "failed" or bool(item.get("error")),
                )
            )
        return result


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _message(value: Any) -> str:
    text = value.get("message") if isinstance(value, dict) else value
    if not isinstance(text, str) or not text:
        return "Codex could not finish this turn."
    lower = text.lower()
    if "usage limit" in lower or "rate limit" in lower or "quota" in lower:
        return f"Codex's usage limit was reached. {text}"
    if "unauthorized" in lower or "not logged in" in lower or "401" in lower:
        return "Codex is not logged in. Log in from Settings."
    return text


def _tool(item: dict[str, Any]) -> tuple[str, Any] | None:
    match item.get("type"):
        case "command_execution":
            return "Shell", {"command": item.get("command", "")}
        case "mcp_tool_call":
            return f"mcp__{item.get('server', 'specs')}__{item.get('tool', 'tool')}", item.get(
                "arguments", {}
            )
        case "web_search":
            return "Search", {"query": item.get("query", "")}
        case "file_change":
            return "Write", {"changes": item.get("changes", [])}
        case "todo_list":
            return "Plan", {"items": item.get("items", [])}
    return None
