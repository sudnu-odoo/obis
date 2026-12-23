"""The local HTTP server between the windows and the backend.

Only this computer can reach it (127.0.0.1), and every request must carry the
secret token the app generated at launch, so other local programs or web pages
cannot drive it.
"""

import asyncio
import contextlib
import logging
import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from odoo_ai.app.events import EventBus
from odoo_ai.app.registry import CommandError, dispatch

TOKEN_HEADER = "x-app-token"
log = logging.getLogger(__name__)


def create_server(ctx: Any, bus: EventBus, ui_dir: Path | None, token: str) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        bus.bind(asyncio.get_running_loop())
        yield

    server = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @server.post("/api/invoke/{name}")
    async def invoke(name: str, request: Request) -> JSONResponse:
        if not secrets.compare_digest(request.headers.get(TOKEN_HEADER, ""), token):
            return JSONResponse("Not allowed", status_code=403)
        body = await request.body()
        args = await request.json() if body else {}
        try:
            return JSONResponse(await dispatch(name, args or {}, ctx))
        except (CommandError, ValidationError, ValueError, OSError) as error:
            return JSONResponse(str(error), status_code=400)
        except Exception as error:
            log.exception("Command %s failed", name)
            return JSONResponse(f"Something went wrong: {error}", status_code=500)

    @server.websocket("/api/events")
    async def events(socket: WebSocket) -> None:
        if not secrets.compare_digest(socket.query_params.get("token", ""), token):
            await socket.close(code=4403)
            return
        await socket.accept()
        with bus.subscribe() as queue:
            try:
                while True:
                    await socket.send_json(await queue.get())
            except WebSocketDisconnect:
                pass

    if ui_dir is not None and ui_dir.is_dir():
        server.mount("/assets", StaticFiles(directory=ui_dir / "assets"), name="assets")

        @server.get("/{path:path}")
        async def page(path: str) -> FileResponse:
            file = (ui_dir / path).resolve()
            if path and file.is_file() and file.is_relative_to(ui_dir.resolve()):
                return FileResponse(file)
            return FileResponse(ui_dir / "index.html")

    return server
