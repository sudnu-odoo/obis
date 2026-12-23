"""Builds the `agy` command line for one chat turn, and its per-session MCP config."""

import re
from pathlib import Path

from odoo_ai.core import models
from odoo_ai.core.assistant import (
    MCP_SERVER_NAME,
    SYSTEM_PROMPT,
    DiagramTools,
    TurnSpec,
    compact_json,
    mcp_config,
)
from odoo_ai.core.fsutil import write_atomic
from odoo_ai.core.providers import Provider

MAX_ARGUMENT = 128 * 1024
"""Linux's longest single argument (`MAX_ARG_STRLEN`), its closing NUL included."""


class PromptTooLongError(ValueError):
    pass


def args(spec: TurnSpec) -> list[str]:
    """Unlike Claude, agy takes the prompt as an argument and has no system-prompt flag,
    so our instructions lead the first message.

    agy names conversations itself, so a turn resumes `spec.conversation_id`;
    `spec.session_id`/`spec.resume` are unused. `spec.write_files` is ignored: agy
    documents no rule allowing edits to one file only. Raises PromptTooLongError when the
    prompt does not fit in one program argument."""
    prompt = _prompt(spec)
    # agy documents no other way to take a plain prompt, and Linux caps one argument.
    if len(prompt.encode()) >= MAX_ARGUMENT:
        size = -(-len(prompt.encode()) // 1024)
        raise PromptTooLongError(
            "This message is too long for Antigravity: with the instructions, the project's "
            f"context and its memory it takes {size} KB, and at most {MAX_ARGUMENT // 1024} KB "
            "can be given. Shorten the project's instructions or memory, or use Claude for "
            "this project."
        )
    a = ["-p", prompt, "--output-format", "stream-json"]
    if spec.diagram_tools is not None:
        # Headless runs cannot ask the user: pre-approve every tool of our server.
        settings = {"permissions": {"allow": [f"mcp({MCP_SERVER_NAME}/*)"]}}
        a += ["--settings", compact_json(settings)]
    if spec.conversation_id is not None:
        a += ["--conversation", spec.conversation_id]
    for folder in spec.read_dirs:
        a += ["--add-dir", str(folder)]
    # agy's own default (Flash High) is slow and quota-hungry: use the app's default.
    model = spec.model or models.default_model(Provider.ANTIGRAVITY)
    a += ["--model", model]
    # Some models carry their effort in their id: agy refuses a second one.
    if spec.effort is not None and models.built_in_effort(model) is None:
        a += ["--effort", spec.effort.value]
    return a


def _prompt(spec: TurnSpec) -> str:
    if spec.conversation_id is None:
        return f"{SYSTEM_PROMPT}\n\n{_sources_note(spec.read_dirs)}\n\n---\n\n{spec.prompt}"
    # A leading dash would be read as a flag.
    return f" {spec.prompt}" if spec.prompt.startswith("-") else spec.prompt


def _sources_note(dirs: list[Path]) -> str:
    """agy can read `--add-dir` folders but does not tell the model about them, so it
    would otherwise search the whole disk."""
    if not dirs:
        return (
            "No Odoo source is available on this computer for this session: rely on the "
            "local Odoo screenshots, and do not search the disk for it."
        )
    listed = "\n".join(f"- {_source_label(d)}: {d}" for d in dirs)
    return (
        "The Odoo source (read-only; use the folders of the client's version) is here:\n"
        f"{listed}\n"
        "Search only there, with targeted commands, several at once "
        '(e.g. `grep -rn "def action_confirm" <dir>/addons/sale/models`). '
        "Do not look for Odoo anywhere else on the disk."
    )


def _source_label(folder: Path) -> str:
    """ "Odoo 19.0 Community", read from Odoo's own files: a folder's name does not
    always say its version. Enterprise has no version file: Community next to it tells."""
    if (folder / "odoo-bin").is_file() or (folder / "odoo/release.py").is_file():
        edition, version = "Community", _release_version(folder)
    else:
        edition, version = "Enterprise", _release_version(folder.parent / "odoo")
    return f"Odoo {version} {edition}" if version else f"Odoo {edition}"


_VERSION_INFO = re.compile(r"^\s*version_info[^(]*\(([^,]+),([^,)]+)", re.MULTILINE)


def _release_version(community: Path) -> str | None:
    """`version_info = (19, 0, …)` -> "19.0", `('saas~18', 2, …)` -> "saas-18.2"."""
    try:
        found = _VERSION_INFO.search((community / "odoo/release.py").read_text())
    except OSError:
        return None
    if found is None:
        return None
    major, minor = (part.strip().strip("'\"") for part in found.groups())
    return f"{major.replace('saas~', 'saas-')}.{minor}"


def write_mcp_config(session_dir: Path, tools: DiagramTools) -> None:
    """`<session>/.agents/mcp_config.json`, where agy looks for the workspace's servers."""
    folder = session_dir / ".agents"
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(folder / "mcp_config.json", compact_json(mcp_config(tools)).encode())
