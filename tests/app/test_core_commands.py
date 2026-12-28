"""Projects, sessions, settings and skills commands, called as the UI calls them."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from obis.app.commands import projects, sessions, settings, skills  # noqa: F401
from obis.app.events import EventBus
from obis.app.server import TOKEN_HEADER, create_server
from obis.core.running import RunningSessions
from obis.core.settings import SettingsStore
from obis.core.transcript import Assistant, User
from obis.core.workspace import Workspace


class Harness:
    def __init__(self, root: Path) -> None:
        self.root = root / "OdooSpecs"
        self.ctx = SimpleNamespace(
            workspace=Workspace(self.root),
            settings=SettingsStore(root / "cfg/settings.json"),
            assistants=SimpleNamespace(running=RunningSessions()),
        )
        self.client = TestClient(create_server(self.ctx, EventBus(), None, "t"))

    def call(self, name: str, args: dict | None = None):
        reply = self.client.post(
            f"/api/invoke/{name}", json=args or {}, headers={TOKEN_HEADER: "t"}
        )
        if reply.status_code != 200:
            raise RuntimeError(reply.json())
        return reply.json()

    def new_session(self) -> str:
        self.call("create_project", {"name": "Acme"})
        return self.call("create_session", {"project": "Acme", "title": "Delivery"})["id"]


@pytest.fixture
def h(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


def test_project_and_session_lifecycle(h: Harness):
    assert h.call("list_projects") == []
    id = h.new_session()

    listed = h.call("list_projects")
    assert listed[0]["name"] == "Acme"
    assert listed[0]["pinned"] is None
    meta = listed[0]["sessions"][0]
    assert meta["title"] == "Delivery"
    assert "pinned" not in meta and "paused" not in meta
    assert (meta["database"], meta["hosting"], meta["mode"]) == (None, None, "auto")

    assert h.call("rename_session", {"sessionId": id, "title": "Renamed"})["title"] == "Renamed"
    data = h.call("load_session", {"sessionId": id})
    assert data["meta"]["title"] == "Renamed"
    assert data["transcript"] == []
    assert json.loads(data["scene"])["type"] == "excalidraw"

    h.call("delete_session", {"sessionId": id})
    assert h.call("list_projects")[0]["sessions"] == []
    h.call("restore_session", {"sessionId": id})
    assert h.call("list_projects")[0]["sessions"][0]["id"] == id


def test_a_session_outside_a_project_lists_its_own_results(h: Harness):
    id = h.call("create_session", {"project": "", "title": "Quick question"})["id"]
    outputs = h.root / ".sessions" / id / "outputs"
    outputs.mkdir()
    (outputs / "scores.csv").write_text("a,b")
    results = h.call("session_results", {"sessionId": id})
    assert [(f["shown"], f["output"]) for f in results["files"]] == [("scores.csv", True)]
    assert results["drawings"] == []


def test_errors_come_back_as_readable_messages(h: Harness):
    id = h.new_session()
    with pytest.raises(RuntimeError, match="already exists"):
        h.call("create_project", {"name": "Acme"})
    with pytest.raises(RuntimeError, match="not valid JSON"):
        h.call("save_scene", {"sessionId": id, "scene": "nope"})


def test_scene_saves_round_trip(h: Harness):
    id = h.new_session()
    scene = '{"type":"excalidraw","version":2,"elements":[{"id":"a"}],"appState":{},"files":{}}'
    h.call("save_scene", {"sessionId": id, "scene": scene})
    assert h.call("load_session", {"sessionId": id})["scene"] == scene
    assert h.call("load_scene", {"sessionId": id}) == scene


def test_a_running_session_cannot_be_changed(h: Harness):
    id = h.new_session()
    with h.ctx.assistants.running.reserve([id]):
        with pytest.raises(RuntimeError, match="Stop the assistant"):
            h.call("delete_session", {"sessionId": id})
        with pytest.raises(RuntimeError, match="Stop the assistant"):
            h.call("rename_project", {"project": "Acme", "name": "Beta"})
    h.call("rename_project", {"project": "Acme", "name": "Beta"})
    assert h.call("list_projects")[0]["name"] == "Beta"


def test_session_settings_are_saved(h: Harness):
    id = h.new_session()
    h.call("set_session_hosting", {"sessionId": id, "hosting": "sh"})
    h.call("set_session_version", {"sessionId": id, "version": "saas-19.2"})
    h.call("set_session_mode", {"sessionId": id, "mode": "deeper"})
    h.call("pin_session", {"sessionId": id, "pinned": True})
    meta = h.call("load_session", {"sessionId": id})["meta"]
    assert (meta["hosting"], meta["version"], meta["mode"], meta["pinned"]) == (
        "sh",
        "saas-19.2",
        "deeper",
        True,
    )


def test_settings_default_then_round_trip(h: Harness):
    defaults = h.call("get_settings")
    assert defaults == {
        "provider": "claude",
        "defaultVersion": "20.0",
        "demoData": True,
        "autoUpdateCheck": True,
    }
    new = {**defaults, "defaultVersion": "18.0", "demoData": False, "autoUpdateCheck": False}
    h.call("save_settings", {"settings": new})
    assert h.call("get_settings") == new


def test_sessions_are_found_by_what_was_said_in_them(h: Harness):
    id = h.new_session()
    h.ctx.workspace.append_transcript(
        id, [User(text="Show the incoterm on the quotation"), Assistant(text="Done.")]
    )
    hits = h.call("search_sessions", {"query": "incoterm"})
    assert hits[0]["project"] == "Acme"
    assert hits[0]["session"]["id"] == id
    assert "incoterm" in hits[0]["snippets"][0]
    assert h.call("search_sessions", {"query": "zzz"}) == []


def test_skills_are_written_listed_and_kept_apart_from_built_in_ones(h: Harness):
    saved = h.call(
        "save_skill",
        {
            "id": None,
            "draft": {"name": "Returns", "description": "Customer returns.", "body": "Route."},
        },
    )
    assert saved["id"] == "returns"
    listed = h.call("list_skills")
    assert any(s["id"] == "impact-check" and s["builtIn"] is True for s in listed)
    assert any(s["id"] == "returns" and s["builtIn"] is False for s in listed)
    with pytest.raises(RuntimeError, match="Built-in"):
        h.call("delete_skill", {"id": "impact-check"})
    h.call("delete_skill", {"id": "returns"})


def test_a_project_s_context_and_files_reach_the_ui_in_its_shape(h: Harness, tmp_path: Path):
    h.new_session()
    notes = tmp_path / "notes.md"
    notes.write_text("Kickoff")
    h.call("set_project_instructions", {"project": "Acme", "text": "One warehouse."})
    assert h.call("add_project_file", {"project": "Acme", "path": str(notes)}) == {
        "name": "notes.md",
        "bytes": 7,
    }
    context = h.call("project_context", {"project": "Acme"})
    assert context["instructions"] == "One warehouse."
    assert context["moduleFolders"] == []
    opened = h.call("open_project_file", {"project": "Acme", "sessionId": None, "name": "notes.md"})
    assert opened == {"text": "Kickoff", "image": None}
    overview = h.call("project_overview", {"project": "Acme"})
    assert overview["files"][0] == {
        "name": "notes.md",
        "shown": "notes.md",
        "sessionId": None,
        "output": False,
        "sessionTitle": None,
        "bytes": 7,
    }
