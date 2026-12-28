"""Where the app keeps its files. Every location is decided here, nowhere else."""

import os
from pathlib import Path

APP_ID = "obis"


def _xdg(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback)


def workspace_dir() -> Path:
    """Projects and their sessions, visible to the user."""
    return Path(os.environ.get("OBIS_WORKSPACE") or Path.home() / "Obis")


def data_dir() -> Path:
    """Odoo sources, runtime state and the GitHub sign-in."""
    return _xdg("XDG_DATA_HOME", ".local/share") / APP_ID


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / APP_ID


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache") / APP_ID


def codex_home(session_id: str) -> Path:
    """Private CLI state, outside the folders the assistant can read."""
    return data_dir() / "codex" / session_id


def session_outputs(session_dir: Path) -> Path:
    return session_dir / "outputs"


def claude_config_dir() -> Path:
    """Claude Code's own folder: its sign-in and conversation history."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def claude_account_file() -> Path:
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return claude_config_dir() / ".claude.json"
    return Path.home() / ".claude.json"


def secret_dirs() -> list[Path]:
    """Folders of passwords and keys, which no assistant may be given."""
    names = (".ssh", ".gnupg", ".aws", ".password-store", ".local/share/keyrings")
    runtime = data_dir() / "runtime"
    obis = [config_dir(), data_dir() / "codex", runtime / "ssh", runtime / "github-token"]
    return [Path.home() / name for name in names] + obis


def codex_auth() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "auth.json"


def codex_models_cache() -> Path:
    return codex_auth().parent / "models_cache.json"


def codex_install_dirs(home: Path) -> list[Path]:
    extensions = home / ".vscode/extensions"
    return [
        Path("/usr/lib/chatgpt/resources"),
        *(
            p / "bin/linux-x86_64"
            for p in sorted(extensions.glob("openai.chatgpt-*"), reverse=True)
        ),
    ]


def ui_dir() -> Path:
    """The built React UI: next to the package when installed, `ui/dist` in a checkout."""
    bundled = Path(__file__).parent / "ui"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parents[2] / "ui" / "dist"
