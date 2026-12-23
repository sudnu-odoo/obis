"""Failures of the Odoo runtime whose message can be shown to the person as is."""


class OdooError(Exception):
    """Something the person can read and act on."""


class NoAccess(OdooError):  # noqa: N818
    """The GitHub account cannot read the repository, or nobody is signed in."""

    def __init__(self) -> None:
        super().__init__("Your GitHub account has no access to Odoo Enterprise yet.")


class GithubTimeout(OdooError):  # noqa: N818
    def __init__(self, seconds: float) -> None:
        super().__init__(f"GitHub did not answer within {seconds:.0f} s.")


class EngineUnavailable(OdooError):  # noqa: N818
    """The container engine cannot be reached; the message says why in plain words."""
