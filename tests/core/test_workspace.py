"""Session workspace against a real (temporary) file system."""

import json
import time
from pathlib import Path

import pytest

from obis.core.providers import Provider
from obis.core.transcript import Assistant, Tool, TranscriptEntry, User
from obis.core.workspace import Workspace

CLAUDE = Provider.CLAUDE


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path / "OdooSpecs")


def names(ws: Workspace) -> list[tuple[str, list[str]]]:
    return [(p.name, [s.title for s in p.sessions]) for p in ws.list()]


def pause() -> None:
    time.sleep(0.005)


def test_new_workspace_is_empty_and_root_is_created(ws: Workspace):
    assert ws.list() == []
    assert ws.root.is_dir()


def test_session_folder_layout(ws: Workspace):
    ws.create_project("Acme Corp")
    s = ws.create_session("Acme Corp", "Delivery window", CLAUDE)
    assert (s.title, s.provider, s.started) == ("Delivery window", CLAUDE, False)

    folder = ws.session_dir(s.id)
    assert folder == ws.root / "Acme Corp" / s.id
    assert (folder / "screenshots").is_dir()
    meta = json.loads((folder / "session.json").read_text())
    assert meta["title"] == "Delivery window"
    scene = json.loads(ws.read_scene(s.id))
    assert scene["type"] == "excalidraw"
    assert scene["elements"] == []


def test_session_json_has_the_rust_shape(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "t", CLAUDE)
    meta = json.loads((ws.session_dir(s.id) / "session.json").read_text())
    assert list(meta) == [
        "id",
        "title",
        "provider",
        "created_at",
        "updated_at",
        "started",
        "conversation_id",
        "database",
        "hosting",
        "version",
        "access",
    ]
    assert meta["provider"] == "claude"
    assert meta["access"] == "auto"


@pytest.mark.parametrize("bad", ["", "  ", ".", "..", "a/b", ".hidden", "a\\b"])
def test_invalid_project_names_are_rejected(ws: Workspace, bad: str):
    with pytest.raises(ValueError):
        ws.create_project(bad)
    assert ws.list() == []


def test_project_names_are_trimmed_and_unique(ws: Workspace):
    ws.create_project("  Acme ")
    with pytest.raises(ValueError):
        ws.create_project("Acme")
    assert ws.list()[0].name == "Acme"


def test_projects_by_name_sessions_newest_first(ws: Workspace):
    ws.create_project("Zeta")
    ws.create_project("Alpha")
    first = ws.create_session("Alpha", "first", CLAUDE)
    pause()
    second = ws.create_session("Alpha", "second", CLAUDE)
    pause()
    ws.mark_started(first.id)

    listed = ws.list()
    assert [p.name for p in listed] == ["Alpha", "Zeta"]
    assert [s.id for s in listed[0].sessions] == [first.id, second.id]
    assert listed[0].sessions[0].started


def test_rename_and_delete_session(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "old", CLAUDE)
    assert ws.rename_session(s.id, "  new ").title == "new"
    assert ws.session(s.id).title == "new"
    with pytest.raises(ValueError):
        ws.rename_session(s.id, " ")

    ws.delete_session(s.id)
    assert ws.list()[0].sessions == []
    with pytest.raises(ValueError):
        ws.session(s.id)


def test_a_deleted_session_can_be_brought_back(ws: Workspace):
    s = ws.create_session("", "Quick question", CLAUDE)
    folder = ws.session_dir(s.id)
    ws.delete_session(s.id)
    ws.restore_session(s.id)
    assert ws.session(s.id).title == "Quick question"
    assert ws.session_dir(s.id) == folder


def test_only_the_session_deleted_last_is_kept_until_the_next_start(ws: Workspace):
    first, second = (ws.create_session("", t, CLAUDE) for t in ("first", "second"))
    folders = [ws.session_dir(s.id) for s in (first, second)]
    ws.delete_session(first.id)
    ws.delete_session(second.id)
    assert [f.exists() for f in folders] == [False, True]
    with pytest.raises(ValueError):
        ws.restore_session(first.id)
    ws.purge_deleted()
    assert not folders[1].exists()


def test_deleting_a_project_also_removes_its_deleted_sessions(ws: Workspace, tmp_path: Path):
    ws.create_project("P")
    s = ws.create_session("P", "old", CLAUDE)
    folder = ws.session_dir(s.id)
    ws.delete_session(s.id)
    ws.delete_project("P")
    assert not folder.parent.exists()


def test_delete_project_removes_the_client_and_its_sessions(ws: Workspace, tmp_path: Path):
    ws.create_project("P")
    ws.create_project("Q")
    s = ws.create_session("P", "t", CLAUDE)
    ws.delete_project("P")
    with pytest.raises(ValueError):
        ws.session(s.id)
    assert [p.name for p in ws.list()] == ["Q"]
    for name in ["P", "..", "../outside", "", "/"]:
        with pytest.raises(ValueError):
            ws.delete_project(name)
    assert (tmp_path / "OdooSpecs").is_dir(), "the workspace itself stays"


def test_a_session_needs_no_project(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("", "loose", CLAUDE)
    assert names(ws) == [("", ["loose"]), ("P", [])]
    ws.session(s.id)
    ws.rename_session(s.id, "still loose")


def test_moving_a_session_never_moves_its_folder(ws: Workspace):
    ws.create_project("P")
    ws.create_project("Q")
    s = ws.create_session("P", "s", CLAUDE)
    folder = ws.session_dir(s.id)

    ws.move_session(s.id, "Q")
    assert names(ws) == [("P", []), ("Q", ["s"])]
    assert ws.session_dir(s.id) == folder, "same folder: chats resume"

    ws.move_session(s.id, "")
    assert names(ws)[0] == ("", ["s"])
    with pytest.raises(ValueError):
        ws.move_session(s.id, "Nope")
    t = ws.create_session("", "t", CLAUDE)
    ws.move_session(t.id, "P")
    assert names(ws)[1] == ("P", ["t"])


def test_deleting_a_project_keeps_sessions_moved_out_of_it(ws: Workspace):
    ws.create_project("P")
    ws.create_project("Q")
    stays = ws.create_session("P", "stays", CLAUDE)
    gone = ws.create_session("P", "gone", CLAUDE)
    moved_in = ws.create_session("Q", "moved in", CLAUDE)
    ws.move_session(stays.id, "Q")
    ws.move_session(moved_in.id, "P")

    ws.delete_project("P")
    assert names(ws) == [("Q", ["stays"])]
    for deleted in (gone, moved_in):
        with pytest.raises(ValueError):
            ws.session(deleted.id)
    ws.session(stays.id)
    with pytest.raises(ValueError):
        ws.move_session(stays.id, "P")

    ws.create_project("P")
    assert names(ws)[0] == ("P", [])


def test_sessions_and_projects_can_be_pinned_without_reordering(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "s", CLAUDE)
    ws.pin_session(s.id, True)
    ws.pin_project("P", True)
    p = ws.list()[0]
    assert p.pinned is True
    assert p.sessions[0].pinned is True
    assert p.sessions[0].updated_at == s.updated_at, "pinning is not working on it"

    ws.move_session(s.id, "")
    assert ws.session(s.id).pinned is True
    ws.pin_session(s.id, False)
    ws.pin_project("P", False)
    assert all(p.pinned is not True for p in ws.list())
    assert ws.session(s.id).pinned is not True
    with pytest.raises(ValueError):
        ws.pin_project("Nope", True)


def test_paths_cannot_escape_the_workspace(ws: Workspace, tmp_path: Path):
    ws.create_project("P")
    (tmp_path / "outside").mkdir()
    for id in ["../outside", "..", "/etc", "not-a-uuid"]:
        with pytest.raises(ValueError):
            ws.session_dir(id)
        with pytest.raises(ValueError):
            ws.delete_session(id)
    s = ws.create_session("P", "t", CLAUDE)
    ws.session_dir(s.id)
    with pytest.raises(ValueError):
        ws.create_session("../P", "t", CLAUDE)
    with pytest.raises(ValueError):
        ws.move_session(s.id, "../outside")
    assert (tmp_path / "outside").exists()


def test_unknown_project_or_session_is_an_error(ws: Workspace):
    with pytest.raises(ValueError):
        ws.create_session("Nope", "t", CLAUDE)
    ws.create_project("P")
    with pytest.raises(ValueError):
        ws.session("6f1c2a7e-0000-4000-8000-000000000000")


def test_scene_round_trip_and_validation(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "t", CLAUDE)
    scene = '{"type":"excalidraw","version":2,"elements":[{"id":"x"}],"appState":{},"files":{}}'
    ws.write_scene(s.id, scene)
    assert ws.read_scene(s.id) == scene

    with pytest.raises(ValueError, match="not valid JSON"):
        ws.write_scene(s.id, "not json")
    with pytest.raises(ValueError, match="not an Excalidraw"):
        ws.write_scene(s.id, '{"type":"other"}')
    assert ws.read_scene(s.id) == scene, "bad writes must not clobber"


def test_transcript_append_and_read(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "t", CLAUDE)
    assert ws.read_transcript(s.id) == []

    first: list[TranscriptEntry] = [User(text="hi")]
    second: list[TranscriptEntry] = [
        Tool(name="Read", is_error=False),
        Assistant(text="hello\nthere"),
    ]
    ws.append_transcript(s.id, first)
    ws.append_transcript(s.id, second)

    path = ws.session_dir(s.id) / "transcript.jsonl"
    assert path.read_text().splitlines()[0] == '{"role":"user","text":"hi"}'
    path.write_text(path.read_text() + "garbage line\n")

    assert ws.read_transcript(s.id) == first + second


def test_conversation_id_is_stored_and_old_sessions_still_load(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "t", Provider.ANTIGRAVITY)
    assert s.conversation_id is None
    assert ws.set_conversation_id(s.id, "conv-1").conversation_id == "conv-1"
    assert ws.session(s.id).conversation_id == "conv-1"

    path = ws.session_dir(s.id) / "session.json"
    meta = json.loads(path.read_text())
    del meta["conversation_id"]
    path.write_text(json.dumps(meta))
    assert ws.session(s.id).conversation_id is None


def test_a_session_shows_its_database_and_keeps_it_through_other_changes(ws: Workspace):
    ws.create_project("Acme")
    s = ws.create_session("Acme", "Spec", CLAUDE)
    assert s.database is None, "Auto until chosen"

    ws.set_database(s.id, "specs_db_sales_demo")
    assert ws.session(s.id).database == "specs_db_sales_demo"
    ws.rename_session(s.id, "Renamed")
    assert ws.list()[0].sessions[0].database == "specs_db_sales_demo"

    ws.set_database(s.id, None)
    assert ws.session(s.id).database is None


def test_a_new_session_takes_no_version_or_hosting_from_the_projects_others(ws: Workspace):
    ws.create_project("Acme")
    first = ws.create_session("Acme", "First", CLAUDE)
    ws.set_hosting(first.id, "online")
    ws.set_version(first.id, "saas-19.2")
    pause()
    following = ws.create_session("Acme", "Next", CLAUDE)
    assert (following.hosting, following.version) == (None, None)


def test_a_session_only_takes_a_real_odoo_version(ws: Workspace):
    session = ws.create_session("", "First", CLAUDE)
    for bad in ["19", "saas-", "../19.0", "19.0; rm"]:
        with pytest.raises(ValueError):
            ws.set_version(session.id, bad)


def test_a_session_belongs_to_the_project_it_was_moved_to(ws: Workspace):
    ws.create_project("P")
    ws.create_project("Q")
    s = ws.create_session("P", "s", CLAUDE)
    assert ws.project_of(s.id) == "P"
    ws.move_session(s.id, "Q")
    assert ws.project_of(s.id) == "Q"
    ws.move_session(s.id, "")
    assert ws.project_of(s.id) == ""
    loose = ws.create_session("", "l", CLAUDE)
    assert ws.project_of(loose.id) == ""


def test_a_project_that_cannot_be_fully_deleted_is_gone_and_says_what_is_left(ws: Workspace):
    ws.create_project("P")
    stuck = ws.create_session("P", "stuck", CLAUDE)
    gone = ws.create_session("P", "gone", CLAUDE)
    locked = ws.session_dir(stuck.id) / "screenshots"
    (locked / "a.png").write_text("x")
    locked.chmod(0o555)
    try:
        with pytest.raises(ValueError) as error:
            ws.delete_project("P")
    finally:
        locked.chmod(0o755)
    assert stuck.id in str(error.value)
    with pytest.raises(ValueError):
        ws.session(gone.id)
    assert all(p.name != "P" for p in ws.list()), "no half-deleted project in the list"


def test_session_files_written_by_earlier_versions_load_and_keep_their_values(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "t", CLAUDE)
    path = ws.session_dir(s.id) / "session.json"
    old = {
        "id": s.id,
        "title": "Old",
        "provider": "antigravity",
        "created_at": 1,
        "updated_at": 2,
        "started": True,
        "conversation_id": "c1",
        "hosting": "sh",
        "version": "saas-18.2",
    }
    path.write_text(json.dumps(old))
    meta = ws.list()[0].sessions[0]
    assert meta.provider == Provider.ANTIGRAVITY
    assert meta.hosting == "sh"
    ws.set_hosting(s.id, "online")
    saved = json.loads(path.read_text())
    assert (saved["provider"], saved["hosting"]) == ("antigravity", "online")


def test_renaming_a_project_keeps_its_sessions_including_moved_in_ones(ws: Workspace):
    ws.create_project("Acme")
    inside = ws.create_session("Acme", "Inside", CLAUDE)
    moved = ws.create_session("", "Moved in", CLAUDE)
    ws.move_session(moved.id, "Acme")

    ws.rename_project("Acme", "Acme Corp")

    assert ws.project_of(inside.id) == "Acme Corp"
    assert ws.project_of(moved.id) == "Acme Corp"
    listed = [p.name for p in ws.list()]
    assert "Acme Corp" in listed and "Acme" not in listed
    with pytest.raises(ValueError):
        ws.rename_project("Acme Corp", "")


def test_renaming_a_project_to_an_existing_name_is_refused(ws: Workspace):
    ws.create_project("Acme")
    ws.create_project("Beta")
    with pytest.raises(ValueError):
        ws.rename_project("Acme", "Beta")


def test_switching_provider_pauses_one_conversation_and_resumes_the_other(ws: Workspace):
    ws.create_project("P")
    s = ws.create_session("P", "t", CLAUDE)
    ws.set_conversation_id(s.id, "claude-conv")
    ws.mark_started(s.id)

    meta, since = ws.switch_provider(s.id, Provider.ANTIGRAVITY, 4)
    assert (meta.provider, meta.started, meta.conversation_id, since) == (
        Provider.ANTIGRAVITY,
        False,
        None,
        0,
    )
    saved = json.loads((ws.session_dir(s.id) / "session.json").read_text())
    assert saved["paused"] == {
        "claude": {"started": True, "conversation_id": "claude-conv", "seen": 4}
    }

    meta, since = ws.switch_provider(s.id, CLAUDE, 9)
    assert (meta.provider, meta.started, meta.conversation_id, since) == (
        CLAUDE,
        True,
        "claude-conv",
        4,
    )
    assert set(meta.paused) == {Provider.ANTIGRAVITY}
