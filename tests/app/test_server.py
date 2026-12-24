import json
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import BaseModel

from obis.app.events import EventBus
from obis.app.registry import CommandError, command
from obis.app.server import TOKEN_HEADER, create_server


class Greeting(BaseModel):
    text: str


@command("test_greet")
def greet(ctx: dict, session_id: str, loud: bool = False) -> Greeting:
    text = f"{ctx['greeting']} {session_id}"
    return Greeting(text=text.upper() if loud else text)


@command("test_fail")
def fail() -> None:
    raise CommandError("The database is still downloading.")


@command("test_emit")
def emit(ctx: dict) -> None:
    ctx["bus"].emit("chat-event", Greeting(text="hi"))


def client() -> TestClient:
    bus = EventBus()
    return TestClient(create_server({"greeting": "hello", "bus": bus}, bus, None, "secret"))


def call(c: TestClient, name: str, args: dict | None = None, token: str = "secret"):
    return c.post(f"/api/invoke/{name}", json=args or {}, headers={TOKEN_HEADER: token})


def test_commands_take_the_ui_camel_case_arguments():
    with client() as c:
        reply = call(c, "test_greet", {"sessionId": "s1", "loud": True})
    assert reply.status_code == 200
    assert reply.json() == {"text": "HELLO S1"}


def test_a_failure_reaches_the_ui_as_its_message():
    with client() as c:
        reply = call(c, "test_fail")
    assert reply.status_code == 400
    assert reply.json() == "The database is still downloading."


def test_requests_without_the_launch_token_are_refused():
    with client() as c:
        assert call(c, "test_greet", {"sessionId": "s1"}, token="guess").status_code == 403


def test_unknown_commands_are_reported():
    with client() as c:
        assert call(c, "no_such_command").json() == "Unknown command: no_such_command"


def test_events_reach_every_open_window():
    with client() as c, c.websocket_connect("/api/events?token=secret") as socket:
        call(c, "test_emit")
        assert socket.receive_json() == {"event": "chat-event", "payload": {"text": "hi"}}


@command("test_crash")
def crash() -> None:
    raise RuntimeError("socket closed")


def test_an_unexpected_failure_is_said_plainly():
    with client() as c:
        reply = call(c, "test_crash")
    assert reply.status_code == 500
    assert reply.json().startswith("Something went wrong. Try again")
    assert "socket closed" not in reply.json()


@command("test_missing_file")
def missing_file() -> None:
    Path("/nowhere/spec.excalidraw").read_text()


@command("test_bad_json")
def bad_json() -> None:
    json.loads("{")


def test_a_computer_s_own_error_never_shows_its_code():
    with client() as c:
        missing = call(c, "test_missing_file").json()
        unreadable = call(c, "test_bad_json").json()
    assert missing == "A file that Obis needs is no longer there (spec.excalidraw)."
    assert unreadable.startswith("Something went wrong. Try again")
