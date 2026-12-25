"""Private Codex state using a copy of the existing login, never personal settings."""

import os
import shutil
from pathlib import Path

from obis import paths

FEATURES = [
    "[agents]",
    "enabled = false",
    "[features]",
    "apps = false",
    "plugins = false",
    "hooks = false",
    "memories = false",
    "external_agent_memory_import = false",
    "skip_host_skill_discovery = true",
    "multi_agent_v2 = false",
]


def prepare(name: str) -> Path:
    home = paths.codex_home(name)
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    home.chmod(0o700)
    auth = paths.codex_auth()
    if auth.is_file():
        target = home / "auth.json"
        # Keep isolated refreshes until a newer personal sign-in replaces them.
        if not target.exists() or auth.stat().st_mtime > target.stat().st_mtime:
            shutil.copyfile(auth, target)
            target.chmod(0o600)
    return home


def environment(home: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("CODEX_", "OPENAI_", "CHATGPT_"))
    }
    env["CODEX_HOME"] = str(home)
    return env


def service_home(name: str) -> Path:
    """Model and quota discovery need no threads, tools or personal configuration."""
    home = prepare(name)
    rows = [
        'approval_policy = "never"',
        'default_permissions = ":read-only"',
        "project_doc_max_bytes = 0",
        "suppress_unstable_features_warning = true",
        *FEATURES,
    ]
    (home / "config.toml").write_text("\n".join(rows) + "\n", "utf-8")
    return home
