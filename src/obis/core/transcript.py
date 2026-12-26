"""Chat history as stored in `transcript.jsonl` and shown when a session is reopened."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from obis.core.events import (
    ChatEvent,
    Compacted,
    ContextSize,
    Conversation,
    Finished,
    PlanUsage,
    TextDelta,
    ToolFinished,
    ToolStarted,
    Usage,
    Warning,
)


class User(BaseModel):
    role: Literal["user"] = "user"
    text: str


class Assistant(BaseModel):
    role: Literal["assistant"] = "assistant"
    text: str


class AnswerCheck(BaseModel):
    """How far the assistant checked an answer, and why that far."""

    depth: Literal["balanced", "deeper"]
    reason: str


class Tool(BaseModel):
    role: Literal["tool"] = "tool"
    name: str
    is_error: bool
    check: AnswerCheck | None = Field(default=None, exclude_if=lambda check: check is None)


class Error(BaseModel):
    role: Literal["error"] = "error"
    message: str


class Summarized(BaseModel):
    """From here on, the assistant knows what came before only as a summary."""

    role: Literal["summarized"] = "summarized"


TranscriptEntry = Annotated[
    User | Assistant | Tool | Error | Summarized, Field(discriminator="role")
]

TRANSCRIPT_ENTRY: TypeAdapter[TranscriptEntry] = TypeAdapter(TranscriptEntry)


class TurnRecorder:
    """Folds the events of one assistant turn into transcript entries."""

    def __init__(self) -> None:
        self._entries: list[TranscriptEntry] = []
        # Tool call id -> index of its entry, so parallel results land on the right tool.
        self._tools: dict[str, int] = {}

    def push(self, event: ChatEvent) -> None:
        match event:
            case TextDelta(text=text):
                self._add_text(text)
            case ToolStarted(id=tool_id, name=name, input=given):
                self._tools[tool_id] = len(self._entries)
                self._entries.append(Tool(name=name, is_error=False, check=_check(name, given)))
            case ToolFinished(id=tool_id, is_error=is_error):
                index = self._tools.get(tool_id)
                if index is not None:
                    entry = self._entries[index]
                    if isinstance(entry, Tool):
                        entry.is_error = is_error
            case Finished(is_error=True, message=message):
                self._entries.append(Error(message=message or "Unknown error"))
            case Warning(message=message):
                self._entries.append(Error(message=message))
            case Compacted():
                self._entries.append(Summarized())
            case Finished() | Usage() | ContextSize() | PlanUsage() | Conversation():
                pass

    def finish(self) -> list[TranscriptEntry]:
        return self._entries

    def _add_text(self, text: str) -> None:
        last = self._entries[-1] if self._entries else None
        if isinstance(last, Assistant):
            last.text += text
        else:
            self._entries.append(Assistant(text=text))


def _check(tool: str, given: Any) -> AnswerCheck | None:
    if not tool.endswith("odoo_look_up"):
        return None
    try:
        return AnswerCheck.model_validate(given)
    except ValidationError:
        return None
