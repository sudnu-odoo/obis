"""Failures said plainly: what happened and what to do."""

import errno
import re
from pathlib import Path

UNEXPECTED = "Something went wrong. Try again; if it keeps happening, restart Obis."
_CODE = re.compile(r"[a-z]+(_[a-z]+)+")
"""An internal name such as `error_during_execution`, which tells the person nothing."""


def plain(error: Exception) -> str:
    """The message for a failure of the computer (a file, the disk, the network) rather
    than of a feature, whose errors already speak to the person."""
    if not isinstance(error, OSError):
        return UNEXPECTED
    name = f" ({Path(str(error.filename)).name})" if error.filename else ""
    if isinstance(error, FileNotFoundError):
        return f"A file that Obis needs is no longer there{name}."
    if isinstance(error, PermissionError):
        return f"Obis is not allowed to use a file or folder{name}. Check its permissions."
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return "The disk is full. Free some space, then try again."
    if isinstance(error, ConnectionError | TimeoutError) or error.errno in _NETWORK:
        return "Obis could not connect. Check your internet connection, then try again."
    return UNEXPECTED


_NETWORK = (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN)


def friendly(message: str) -> str:
    """The message to show for an assistant's failure; unknown ones stay as they are."""
    lower = message.lower()
    if "quota reached" in lower or "resource_exhausted" in lower:
        wait = _resets_in(message)
        when = f" It comes back in about {wait}." if wait else ""
        return (
            f"This assistant's usage quota is used up for now.{when} Meanwhile, start a new "
            "session with another assistant (pick its model in the menu)."
        )
    if "no capacity available" in lower or "code 503" in lower:
        return (
            "The assistant's servers are busy right now. Try again in a minute, or pick "
            "another model."
        )
    if any(s in lower for s in ("usage limit", "hit your limit", "rate limit")):
        return (
            "Your plan's usage limit is reached for now. Try again later, or start a new "
            "session with another assistant."
        )
    if any(s in lower for s in ("not logged in", "please run /login", "invalid api key")):
        return (
            "The assistant is logged out. Log in again from the model menu, then resend "
            "your message."
        )
    if _CODE.fullmatch(message.strip()):
        return "The assistant stopped before it finished. Try again."
    return message


def _plural(count: int, unit: str) -> str:
    return f"{count} {unit}{'' if count == 1 else 's'}"


def _resets_in(message: str) -> str | None:
    """ "Resets in 115h11m8s" -> "4 days and 19 hours"."""
    found = re.search(r"Resets in \s*(\d+)\s*h", message)
    if not found:
        return None
    days, hours = divmod(int(found.group(1)), 24)
    if days and hours:
        return f"{_plural(days, 'day')} and {_plural(hours, 'hour')}"
    if days:
        return _plural(days, "day")
    if hours:
        return _plural(hours, "hour")
    return "less than an hour"
