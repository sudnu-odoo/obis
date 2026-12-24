"""Provider-neutral chat events streamed to the UI."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter


class PlanWindow(BaseModel):
    """One rate-limit window: fraction used (0..=1) and when it resets (unix seconds)."""

    utilization: float
    resets_at: int


class TextDelta(BaseModel):
    """A piece of assistant text, to append to the current reply."""

    kind: Literal["text_delta"] = "text_delta"
    text: str


class ToolStarted(BaseModel):
    kind: Literal["tool_started"] = "tool_started"
    id: str
    name: str
    input: Any


class ToolFinished(BaseModel):
    kind: Literal["tool_finished"] = "tool_finished"
    id: str
    is_error: bool


class Conversation(BaseModel):
    """The provider's own id for this conversation, needed to resume it later."""

    kind: Literal["conversation"] = "conversation"
    id: str


class Usage(BaseModel):
    """Token usage for the turn, reported by the CLI at the end."""

    kind: Literal["usage"] = "usage"
    input_tokens: int
    output_tokens: int
    context_window: int | None = None
    """How many tokens a conversation with this model can hold, when the CLI says so."""


class ContextSize(BaseModel):
    """How long the conversation is now: what the assistant reads again at every step."""

    kind: Literal["context_size"] = "context_size"
    tokens: int


class Compacted(BaseModel):
    """The conversation was replaced by a summary, to free room."""

    kind: Literal["compacted"] = "compacted"


class PlanUsage(BaseModel):
    """How much of the subscription's rate-limit windows is used (live-only)."""

    kind: Literal["plan_usage"] = "plan_usage"
    five_hour: PlanWindow | None
    seven_day: PlanWindow | None


class Warning(BaseModel):
    """Something the person should know about while the assistant still answers."""

    kind: Literal["warning"] = "warning"
    message: str


class Finished(BaseModel):
    """The turn is over. `message` explains the failure when `is_error`."""

    kind: Literal["finished"] = "finished"
    is_error: bool
    message: str | None = None


ChatEvent = Annotated[
    TextDelta
    | ToolStarted
    | ToolFinished
    | Conversation
    | Usage
    | ContextSize
    | Compacted
    | PlanUsage
    | Warning
    | Finished,
    Field(discriminator="kind"),
]

CHAT_EVENT: TypeAdapter[ChatEvent] = TypeAdapter(ChatEvent)
