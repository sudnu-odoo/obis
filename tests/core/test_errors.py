import errno

import pytest

from obis.core.errors import UNEXPECTED, friendly, plain


def test_a_used_up_quota_says_when_it_comes_back_and_what_to_do():
    said = friendly(
        "Individual quota reached. Please upgrade your subscription to increase your "
        "limits. Resets in 115h11m8s."
    )
    assert "quota is used up" in said
    assert "about 4 days and 19 hours" in said
    assert "another assistant" in said


def test_busy_servers_limits_and_logouts_are_explained():
    assert "busy right now" in friendly(
        "API error (attempt 1): UNAVAILABLE (code 503): No capacity available for model "
        "gemini-3.8-flash-high"
    )
    assert "usage limit is reached" in friendly("Claude AI usage limit reached|1764000000")
    assert "logged out" in friendly("Invalid API key · Please run /login")


def test_anything_else_is_shown_as_it_is():
    assert friendly("The diagram file is missing.") == "The diagram file is missing."


def test_an_internal_code_is_never_shown():
    assert friendly("error_during_execution").startswith("The assistant stopped before")
    assert friendly("It could not read the file.") == "It could not read the file."


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (OSError(errno.ENOSPC, "No space left on device"), "The disk is full."),
        (ConnectionRefusedError(111, "Connection refused"), "could not connect"),
        (PermissionError(13, "Permission denied", "/home/u/Obis/notes.md"), "(notes.md)"),
        (RuntimeError("socket closed"), UNEXPECTED),
    ],
)
def test_a_computer_s_failure_is_said_plainly(error, said):
    text = plain(error)
    assert said in text
    assert "Errno" not in text
    assert "/home" not in text
