import pytest

from odoo_ai.core.running import RunningSessions


def test_a_reserved_session_blocks_a_turn_and_other_reservations():
    sessions = RunningSessions()
    held = sessions.reserve(["a", "b"])
    assert sessions.reserve_turn("a") is None
    assert sessions.reserve(["b", "c"]) is None
    # All or nothing: "c" was not left reserved by the failed attempt.
    assert sessions.reserve(["c"]) is not None
    held.release()
    assert sessions.reserve_turn("a") is not None


def test_a_turn_blocks_changes_and_is_listed_until_released():
    sessions = RunningSessions()
    turn, _ = sessions.reserve_turn("a")
    _busy = sessions.reserve(["b"])
    assert sessions.reserve(["a"]) is None
    assert sessions.turns() == ["a"]
    turn.release()
    assert sessions.turns() == []
    assert sessions.reserve(["a"]) is not None


def test_cancel_fires_the_signal_but_keeps_the_session_reserved():
    sessions = RunningSessions()
    _turn, cancel = sessions.reserve_turn("a")
    sessions.cancel("a")
    assert cancel.is_set()
    assert sessions.reserve_turn("a") is None


def test_a_failing_holder_frees_the_session():
    sessions = RunningSessions()

    def crash() -> None:
        with sessions.reserve_turn("a")[0]:
            raise RuntimeError("turn crashed")

    with pytest.raises(RuntimeError):
        crash()
    assert sessions.reserve_turn("a") is not None
