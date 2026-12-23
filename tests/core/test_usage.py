import pytest

from odoo_ai.app.registry import to_json
from odoo_ai.core.usage import (
    ClaudeSignIn,
    UsageCache,
    UsageWindow,
    claude_error,
    parse_claude_usage,
    read_claude_sign_in,
)


def test_reads_both_windows_and_keeps_percent_in_range():
    session, weekly = parse_claude_usage(
        '{"five_hour":{"utilization":12.5,"resets_at":"2026-12-23T15:00:00+00:00"},'
        '"seven_day":{"utilization":144,"resets_at":1767000000},"seven_day_opus":null}'
    )
    assert session == UsageWindow(used_percent=12.5, resets_at="2026-12-23T15:00:00+00:00")
    assert weekly.used_percent == 100.0
    assert weekly.resets_at == "1767000000"


def test_a_missing_or_empty_window_is_none():
    assert parse_claude_usage('{"five_hour":null}') == (None, None)
    with pytest.raises(ValueError):
        parse_claude_usage("<html>")


def test_reads_the_sign_in_and_its_plan(tmp_path):
    path = tmp_path / ".credentials.json"
    path.write_text('{"claudeAiOauth":{"accessToken":"tok","subscriptionType":"team"}}')
    assert read_claude_sign_in(path) == ClaudeSignIn(access_token="tok", plan="Team")
    path.write_text('{"mcpOAuth":{}}')
    assert read_claude_sign_in(path) is None
    assert read_claude_sign_in(tmp_path / "none.json") is None


def test_a_failed_refresh_keeps_the_last_windows_with_the_error():
    cache = UsageCache()
    window = UsageWindow(used_percent=44.0, resets_at=None)
    ok = cache.record_claude("Team", (None, window), 1)
    assert ok.error is None
    assert cache.fresh_claude(False) == ok
    assert cache.fresh_claude(True) is None

    failed = cache.record_claude(None, claude_error(429), 2)
    assert failed.weekly == window
    assert failed.updated_at == 1
    assert failed.plan == "Team"
    assert failed.error == "Claude usage is rate limited right now."
    # A failure is retried at the next refresh, not held for a minute.
    assert cache.fresh_claude(False) is None


def test_a_first_failure_has_no_windows():
    failed = UsageCache().record_claude(None, claude_error(401), 5)
    assert failed.session is None and failed.updated_at is None
    assert "sign in again" in failed.error


def test_usage_is_sent_in_the_uis_shape():
    usage = UsageCache().record_claude(
        "Max", (UsageWindow(used_percent=1, resets_at=None), None), 7
    )
    assert to_json(usage) == {
        "provider": "claude",
        "plan": "Max",
        "session": {"usedPercent": 1.0, "resetsAt": None},
        "weekly": None,
        "available": True,
        "error": None,
        "updatedAt": 7,
    }
