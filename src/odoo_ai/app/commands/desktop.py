"""Native dialogs, links and the separate diagram window."""

from pathlib import Path

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import CommandError, command


@command()
def pick_folder(ctx: AppContext, title: str = "") -> str | None:
    return ctx.desktop.pick_folder(title)


@command()
def pick_file(ctx: AppContext, title: str, extensions: list[str]) -> str | None:
    return ctx.desktop.pick_file(title, extensions)


@command()
def pick_save_path(
    ctx: AppContext, title: str, suggested_name: str, extensions: list[str]
) -> str | None:
    return ctx.desktop.pick_save_path(title, suggested_name, extensions)


@command()
def set_zoom(ctx: AppContext, size: float) -> None:
    ctx.desktop.set_zoom(size)


@command()
def confirm(ctx: AppContext, message: str, title: str) -> bool:
    return ctx.desktop.confirm(message, title)


@command()
def open_url(ctx: AppContext, url: str) -> None:
    if not url.startswith(("http://", "https://")):
        raise CommandError("Only web links can be opened.")
    ctx.desktop.open_url(url)


@command()
def write_file(path: str, contents: list[int]) -> None:
    Path(path).write_bytes(bytes(contents))


@command()
def open_diagram_window(ctx: AppContext, project: str, session_id: str, title: str) -> None:
    ctx.desktop.open_diagram({"project": project, "sessionId": session_id, "title": title})


@command()
def dock_diagram_window(ctx: AppContext) -> None:
    ctx.desktop.dock_diagram()
