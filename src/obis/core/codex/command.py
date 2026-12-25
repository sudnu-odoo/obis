"""An isolated Codex home and a least-privilege permission profile for each session."""

import json
import sys
from pathlib import Path

from obis import paths
from obis.core.assistant import SYSTEM_PROMPT, CliInvocation, TurnSpec, mcp_config
from obis.core.codex import state
from obis.core.codex.catalog import DEFAULT_MODEL
from obis.core.codex.parse import Parser


def invocation(spec: TurnSpec, session_dir: Path) -> CliInvocation:
    home = state.prepare(spec.session_id)
    config = _config(spec, session_dir)
    (home / "config.toml").write_text(config, "utf-8")
    args = ["exec", "--json", "--strict-config", "--skip-git-repo-check", "--ignore-rules"]
    args += ["-C", str(session_dir)]
    args += ["--model", spec.model or DEFAULT_MODEL]
    args += ["-c", f"model_reasoning_effort={_quoted(spec.effort.value if spec.effort else 'low')}"]
    if spec.resume and spec.conversation_id:
        args += ["resume", spec.conversation_id]
    args.append("-")
    prompt = spec.prompt.replace("(Edit or Write that file)", "(use project_memory_write)")
    prompt = prompt.replace("with your Read tool", "with your file-reading tools")
    return CliInvocation(args=args, stdin=prompt, parse=Parser(), env=state.environment(home))


def _quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _config(spec: TurnSpec, session_dir: Path) -> str:
    instructions = SYSTEM_PROMPT.replace("with your Read tool", "with your file-reading tools")
    instructions += (
        "\nUse only the supplied session guides and tools. Never read screenshots as images; "
        "spec_build takes them. Read source files with precise searches. "
        "Use the specs MCP tools for drawings and spreadsheets. "
        "Do not start other agents. "
        "Save project memory with the project_memory_write tool, replacing its text with "
        "the existing memory plus useful new lines. Other project files are read-only."
        " When a tool is still running, wait 60000 milliseconds between polls. "
        "A short empty poll repeats the whole context and wastes usage. "
        "After a validation error, correct the rejected arguments before calling dependent tools."
    )
    rows = [
        'approval_policy = "never"',
        'default_permissions = "obis"',
        'web_search = "disabled"',
        "project_doc_max_bytes = 0",
        "suppress_unstable_features_warning = true",
        'project_root_markers = ["guides"]',
        f"developer_instructions = {_quoted(instructions)}",
        f"[projects.{_quoted(str(session_dir.resolve()))}]",
        'trust_level = "trusted"',
        *state.FEATURES,
        "[shell_environment_policy]",
        'inherit = "none"',
        'set = { PATH = "/usr/local/bin:/usr/bin:/bin" }',
        "[permissions.obis.filesystem]",
        '":minimal" = "read"',
    ]
    grants = {str(p.resolve()): "read" for p in [session_dir, *spec.read_dirs]}
    if spec.program is not None:
        grants[str(spec.program.resolve().parent)] = "read"
    outputs = paths.session_outputs(session_dir)
    outputs.mkdir(exist_ok=True)
    grants[str(outputs.resolve())] = "write"
    for file in spec.write_files:
        if not file.exists():
            file.touch()
        grants[str(file.resolve())] = "read"
    for path, access in grants.items():
        rows.append(f"{_quoted(path)} = {_quoted(access)}")
    rows += ["[permissions.obis.network]", "enabled = false"]
    if spec.write_files:
        rows += [
            "[mcp_servers.project_memory]",
            'default_tools_approval_mode = "approve"',
            "required = true",
            f"command = {_quoted(sys.executable)}",
            f"args = {json.dumps(['-m', 'obis.mcp.memory', str(spec.write_files[0].resolve())])}",
        ]
    if spec.diagram_tools is not None:
        for name, server in mcp_config(spec.diagram_tools)["mcpServers"].items():
            rows += [
                f"[mcp_servers.{name}]",
                'default_tools_approval_mode = "approve"',
                "required = true",
                f"command = {_quoted(server['command'])}",
                f"args = {json.dumps(server['args'])}",
                "startup_timeout_sec = 60",
                "tool_timeout_sec = 600",
                'disabled_tools = ["odoo_screenshots"]',
            ]
    return "\n".join(rows) + "\n"
