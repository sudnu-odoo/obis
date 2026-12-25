"""Plan windows from Codex's documented account/rateLimits/read app-server method."""

import contextlib
import json
import os
import select
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from obis import paths
from obis.core.codex import state
from obis.core.providers import Provider
from obis.core.usage import ProviderUsage, UsageWindow

_TIMEOUT = 12


def fetch(program: Path) -> ProviderUsage:
    unavailable = ProviderUsage(provider=Provider.CODEX)
    if not paths.codex_auth().is_file():
        return unavailable
    try:
        home = state.service_home("usage")
        result = _read(program, home)
        return parse(result)
    except (OSError, ValueError, TimeoutError):
        return unavailable


def parse(result: dict[str, Any]) -> ProviderUsage:
    buckets = result.get("rateLimitsByLimitId")
    limits = buckets.get("codex") if isinstance(buckets, dict) else None
    if not isinstance(limits, dict):
        limits = result.get("rateLimits")
    if not isinstance(limits, dict) or limits.get("limitId", "codex") != "codex":
        return ProviderUsage(provider=Provider.CODEX)
    session, weekly = _window(limits.get("primary")), _window(limits.get("secondary"))
    plan = limits.get("planType")
    return ProviderUsage(
        provider=Provider.CODEX,
        plan=plan if isinstance(plan, str) else None,
        session=session,
        weekly=weekly,
        available=session is not None or weekly is not None,
        updated_at=int(time.time() * 1000),
    )


def _window(value: Any) -> UsageWindow | None:
    if not isinstance(value, dict):
        return None
    percent, reset = value.get("usedPercent"), value.get("resetsAt")
    if isinstance(percent, bool) or not isinstance(percent, (int, float)):
        return None
    if not 0 <= percent <= 100:
        return None
    return UsageWindow(
        used_percent=percent,
        resets_at=str(reset) if isinstance(reset, int) and not isinstance(reset, bool) else None,
    )


def _send(process: subprocess.Popen[bytes], message: dict[str, Any]) -> None:
    assert process.stdin is not None
    process.stdin.write((json.dumps(message) + "\n").encode())
    process.stdin.flush()


def _read(program: Path, home: Path) -> dict[str, Any]:
    process = subprocess.Popen(
        [str(program), "app-server"],
        cwd=home,
        env=state.environment(home),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        _send(
            process,
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "clientInfo": {"name": "obis", "version": "0.1.0"},
                },
            },
        )
        return _responses(process)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                stream.close()


def _responses(process: subprocess.Popen[bytes]) -> dict[str, Any]:
    assert process.stdout is not None
    deadline = time.monotonic() + _TIMEOUT
    buffer = b""
    while time.monotonic() < deadline:
        if not select.select([process.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
            break
        chunk = os.read(process.stdout.fileno(), 65536)
        if not chunk:
            break
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            message = json.loads(line)
            if not isinstance(message, dict):
                continue
            if "error" in message:
                raise ValueError("Codex does not report plan usage.")
            if message.get("id") == 1:
                _send(process, {"method": "initialized"})
                _send(process, {"id": 2, "method": "account/rateLimits/read", "params": {}})
            if message.get("id") == 2 and isinstance(message.get("result"), dict):
                return message["result"]
    raise TimeoutError("Codex did not report plan usage.")
