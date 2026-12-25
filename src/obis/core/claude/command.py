"""Builds the `claude` command line for one chat turn."""

from obis.core.assistant import (
    MCP_SERVER_NAME,
    SYSTEM_PROMPT,
    TurnSpec,
    compact_json,
    mcp_config,
)

ALLOWED_TOOLS = "Read,Grep,Glob"
"""Tools the assistant may use: read-only access to the Odoo source and the session."""

LONG_RESULTS = "Read(//**/tool-results/**)"
"""Where Claude Code saves an answer too long to show. Opened whole, a search result (a full
path on every line) is sent again with every later step: the assistant searches more
precisely, or opens the part of the source file it needs."""


def args(spec: TurnSpec) -> list[str]:
    """The prompt goes on stdin, so `spec.prompt` is not part of these;
    `spec.conversation_id` is unused: Claude Code takes our session id as its own."""
    a = [
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--setting-sources",
        "project",
        "--strict-mcp-config",
        "--append-system-prompt",
        SYSTEM_PROMPT,
    ]
    # Edit and Write exist only when there is a file to change, and the rule below lets
    # them change that file alone: headless runs refuse anything else.
    a += ["--tools", f"{ALLOWED_TOOLS},Edit,Write" if spec.write_files else ALLOWED_TOOLS]
    # Rules for absolute paths start with "//"; an Edit rule covers Write too.
    allowed = ALLOWED_TOOLS + "".join(f",Edit(/{file})" for file in spec.write_files)
    if spec.diagram_tools is not None:
        a += [
            "--mcp-config",
            compact_json(mcp_config(spec.diagram_tools)),
            "--allowedTools",
            # Headless runs cannot ask the user: pre-approve every tool of our server.
            f"{allowed},mcp__{MCP_SERVER_NAME}",
        ]
    else:
        a += ["--allowedTools", allowed]
    # Screens are known from odoo_views and taken by spec_build; opening a screenshot as
    # a picture costs tens of thousands of tokens on every later step.
    a += [
        "--disallowedTools",
        f"Read(./screenshots/**),{LONG_RESULTS},mcp__{MCP_SERVER_NAME}__odoo_screenshots",
    ]
    a += ["--resume" if spec.resume else "--session-id", spec.session_id]
    for folder in spec.read_dirs:
        a += ["--add-dir", str(folder)]
    if spec.model is not None:
        a += ["--model", spec.model]
    if spec.effort is not None:
        a += ["--effort", spec.effort.value]
    return a
