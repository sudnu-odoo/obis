"""Starts the backend server, then opens the window. Closing the window ends the app."""

import argparse
import logging
import secrets
import socket
import sys
import threading
import time

import uvicorn

from obis import paths
from obis.app import commands
from obis.app.context import AppContext
from obis.app.desktop import Desktop
from obis.app.events import EventBus
from obis.app.server import create_server
from obis.core import project_databases
from obis.core.assistants import Assistants
from obis.core.settings import SettingsStore
from obis.core.workspace import Workspace
from obis.mcp.read_ahead import read_ahead
from obis.runtime.runtime import Runtime
from obis.runtime.setup import Setup


def build_context(bus: EventBus, desktop: Desktop) -> AppContext:
    settings = SettingsStore(paths.config_dir() / "settings.json")
    runtime = Runtime(paths.data_dir() / "runtime")
    return AppContext(
        workspace=Workspace(paths.workspace_dir()),
        settings=settings,
        runtime=runtime,
        setup=Setup(runtime, bus.emit, read_source=lambda version: read_ahead(runtime, version)),
        assistants=Assistants(settings, runtime),
        bus=bus,
        desktop=desktop,
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="obis")
    parser.add_argument(
        "--server-only",
        action="store_true",
        help="run the backend without a window (development, with `npm run dev`)",
    )
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    commands.load_all()
    token = "dev" if args.server_only else secrets.token_urlsafe(32)
    port = args.port or _window_port()
    bus = EventBus()
    desktop = Desktop(f"http://127.0.0.1:{port}/?token={token}", bus.emit)
    ctx = build_context(bus, desktop)
    ctx.setup.start_upkeep()
    _give_shared_databases_one_project(ctx.workspace)
    ctx.workspace.purge_deleted()
    server = uvicorn.Server(
        uvicorn.Config(
            create_server(ctx, bus, paths.ui_dir(), token),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    try:
        if args.server_only:
            server.run()
            return
        _serve_in_background(server)
        desktop.run(on_closed=lambda: setattr(server, "should_exit", True))
    finally:
        ctx.runtime.stop_all()


def _serve_in_background(server: uvicorn.Server) -> None:
    """Start serving and return once pages can be loaded: a window opened earlier would
    show the web view's own error page for good."""
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("The app's server did not start.")
        time.sleep(0.02)


def _give_shared_databases_one_project(workspace: Workspace) -> None:
    """Databases linked to several projects by older versions now belong to one."""

    def run() -> None:
        try:
            notes = project_databases.give_shared_databases_one_project(workspace)
        except (OSError, ValueError) as error:
            print(f"could not check the projects' databases: {error}", file=sys.stderr)
            return
        for note in notes:
            print(note, file=sys.stderr)

    threading.Thread(target=run, daemon=True).start()


# The window keeps what the UI saves (theme, text size, layout) per address, so the
# same port every launch is what makes those choices stick.
WINDOW_PORT = 47821


def _window_port() -> int:
    for port in (WINDOW_PORT, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return int(probe.getsockname()[1])
    raise OSError("No free local port for the window.")


if __name__ == "__main__":
    main()
