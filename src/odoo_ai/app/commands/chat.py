"""Chat turns: sending, stopping, and files attached to a message."""

from pathlib import Path

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command
from odoo_ai.core import attachments as attachments_module
from odoo_ai.core.attachments import Attachment
from odoo_ai.core.events import ChatEvent
from odoo_ai.core.turn import TurnRequest
from odoo_ai.runtime.models import CamelModel

CHAT_EVENT = "chat-event"


class ChatEventPayload(CamelModel):
    session_id: str
    event: ChatEvent


@command()
def send_message(
    ctx: AppContext,
    *,
    session_id: str,
    text: str,
    model: str | None = None,
    effort: str | None = None,
    attachments: list[Attachment] | None = None,
) -> None:
    """Start a turn in the background. Progress arrives as "chat-event" events, always
    ending with a `finished` one."""
    session = ctx.workspace.session(session_id)
    request = TurnRequest(
        session=session,
        text=attachments_module.with_mention(text, attachments or []),
        model=model,
        effort=effort,
    )

    def emit(event: ChatEvent) -> None:
        ctx.bus.emit(CHAT_EVENT, ChatEventPayload(session_id=session_id, event=event))

    ctx.assistants.start_turn(ctx.workspace, request, emit)


@command()
def attach_file(ctx: AppContext, session_id: str, path: Path) -> Attachment:
    return attachments_module.attach(ctx.workspace.session_dir(session_id), path)


@command()
def running_sessions(ctx: AppContext) -> list[str]:
    """Sessions whose assistant is answering right now, so the UI can offer Stop."""
    return ctx.assistants.running.turns()


@command()
def cancel_turn(ctx: AppContext, session_id: str) -> None:
    ctx.assistants.running.cancel(session_id)
