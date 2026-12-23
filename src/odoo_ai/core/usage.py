"""How much of each AI service's plan is used, for the status bar.

Claude Code keeps its sign-in in `.credentials.json`; with it, Anthropic's usage
endpoint reports the 5-hour and weekly windows Claude Code's `/usage` shows. The
endpoint is rate limited, so the last good answer is kept.
"""

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from odoo_ai.core.providers import Provider
from odoo_ai.runtime.models import CamelModel

CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_OAUTH_BETA = "oauth-2025-04-20"
"""The beta the endpoint asks OAuth callers to name."""

MIN_REFRESH = 60.0
"""Seconds: refreshes closer together reuse the last answer, unless forced."""

_TIMEOUT = 10.0


class UsageWindow(CamelModel):
    used_percent: float
    """0-100."""
    resets_at: str | None
    """An RFC 3339 date, or Unix seconds as digits."""


class ProviderUsage(CamelModel):
    provider: Provider
    plan: str | None = None
    session: UsageWindow | None = None
    weekly: UsageWindow | None = None
    available: bool = False
    """False when the service does not report usage or is not signed in."""
    error: str | None = None
    """Why the last refresh failed; the windows are then the last good ones."""
    updated_at: int | None = None
    """Unix milliseconds of the last success."""


Windows = tuple[UsageWindow | None, UsageWindow | None]


@dataclass(frozen=True)
class ClaudeSignIn:
    access_token: str
    plan: str | None


class UsageError(Exception):
    """A refresh failed; the message is for the person."""


def claude_credentials_path() -> Path:
    """`$CLAUDE_CONFIG_DIR/.credentials.json`, else `~/.claude/.credentials.json`:
    Claude Code's own file, not one of the app's."""
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    folder = Path(configured) if configured else Path.home() / ".claude"
    return folder / ".credentials.json"


def read_claude_sign_in(path: Path) -> ClaudeSignIn | None:
    """None when Claude Code is not signed in with a subscription."""
    try:
        oauth = json.loads(path.read_text())["claudeAiOauth"]
        token = oauth["accessToken"].strip()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not token:
        return None
    plan = oauth.get("subscriptionType")
    return ClaudeSignIn(token, _plan_label(plan) if isinstance(plan, str) else None)


def _plan_label(raw: str) -> str:
    raw = raw.strip()
    return raw[:1].upper() + raw[1:]


def _window(value: Any) -> UsageWindow | None:
    if not isinstance(value, dict):
        return None
    used = value.get("utilization", value.get("used_percentage"))
    if not isinstance(used, int | float) or isinstance(used, bool):
        return None
    resets = value.get("resets_at")
    if isinstance(resets, str) and resets.strip():
        resets_at: str | None = resets.strip()
    elif isinstance(resets, int) and not isinstance(resets, bool):
        resets_at = str(resets)
    else:
        resets_at = None
    return UsageWindow(used_percent=min(max(float(used), 0.0), 100.0), resets_at=resets_at)


def parse_claude_usage(body: str) -> Windows:
    """The 5-hour and weekly windows; raises ValueError when the answer is not JSON."""
    answer = json.loads(body)
    if not isinstance(answer, dict):
        return None, None
    return _window(answer.get("five_hour")), _window(answer.get("seven_day"))


def claude_error(status: int) -> str:
    if status in (401, 403):
        return "Claude Code's sign-in has expired. Open Claude Code to sign in again."
    if status == 429:
        return "Claude usage is rate limited right now."
    return f"Anthropic answered {status}."


def fetch_claude(token: str) -> Windows:
    """Ask Anthropic for the windows; raises UsageError with the reason."""
    try:
        answer = httpx.get(
            CLAUDE_USAGE_URL,
            headers={"Authorization": f"Bearer {token}", "anthropic-beta": CLAUDE_OAUTH_BETA},
            timeout=_TIMEOUT,
        )
    except httpx.HTTPError as e:
        raise UsageError("Could not reach Anthropic to check usage.") from e
    if not answer.is_success:
        raise UsageError(claude_error(answer.status_code))
    try:
        return parse_claude_usage(answer.text)
    except ValueError as e:
        raise UsageError("Anthropic's answer could not be read.") from e


class UsageCache:
    """The last Claude answer, so a failed or too-soon refresh shows it again."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._claude: tuple[float, ProviderUsage] | None = None

    def fresh_claude(self, force: bool) -> ProviderUsage | None:
        with self._lock:
            if self._claude is None or force:
                return None
            at, usage = self._claude
            if time.monotonic() - at < MIN_REFRESH and usage.error is None:
                return usage
            return None

    def record_claude(self, plan: str | None, outcome: Windows | str, now_ms: int) -> ProviderUsage:
        """`outcome` is the windows, or the error message of a failed request; a
        failure keeps the last good windows, with the error."""
        with self._lock:
            usage = self._claude_usage(plan, outcome, now_ms)
            self._claude = (time.monotonic(), usage)
            return usage

    def _claude_usage(self, plan: str | None, outcome: Windows | str, now_ms: int) -> ProviderUsage:
        if not isinstance(outcome, str):
            session, weekly = outcome
            return ProviderUsage(
                provider=Provider.CLAUDE,
                plan=plan,
                session=session,
                weekly=weekly,
                available=True,
                updated_at=now_ms,
            )
        last = self._claude[1] if self._claude else None
        if last is not None and last.updated_at is not None:
            return last.model_copy(update={"error": outcome, "plan": plan or last.plan})
        return ProviderUsage(provider=Provider.CLAUDE, plan=plan, available=True, error=outcome)


def claude_not_signed_in() -> ProviderUsage:
    """An API key has no plan windows."""
    return ProviderUsage(provider=Provider.CLAUDE)


def antigravity() -> ProviderUsage:
    """Antigravity's CLI does not report its quota."""
    return ProviderUsage(provider=Provider.ANTIGRAVITY)
