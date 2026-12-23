class ToolError(Exception):
    """A tool call that cannot be done, worded for the assistant."""


def error_text(error: BaseException) -> str:
    """The error with every cause after it, like "outer: inner"."""
    parts = []
    current: BaseException | None = error
    while current is not None:
        parts.append(_message(current))
        current = current.__cause__
    return ": ".join(p for p in parts if p)


def _message(error: BaseException) -> str:
    if isinstance(error, OSError) and error.strerror:
        return f"{error.strerror} (os error {error.errno})"
    return str(error)
