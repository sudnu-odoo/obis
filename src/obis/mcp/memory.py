"""Write only the project memory file supplied by the trusted app at startup.

Codex's Linux sandbox cannot grant writes to an individual file. A tool without a
path argument preserves that boundary without making the project folder writable.
"""

import asyncio
import sys
from pathlib import Path
from typing import Any

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import BaseModel, ConfigDict

from obis.core.fsutil import write_atomic


class MemoryText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class ProjectMemory:
    def __init__(self, file: Path) -> None:
        self._file = file
        self._resolved = file.resolve(strict=True)

    def write(self, text: str) -> None:
        if self._file.is_symlink() or self._file.resolve() != self._resolved:
            raise ValueError("The project memory location changed. Start another turn.")
        write_atomic(self._resolved, text)


def server(memory: ProjectMemory) -> Server:
    async def list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name="project_memory_write",
                    description=(
                        "Replace project memory with existing facts plus useful new lines. "
                        "No personal data."
                    ),
                    input_schema=MemoryText.model_json_schema(),
                )
            ]
        )

    async def call_tool(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            if params.name != "project_memory_write":
                raise ValueError("Unknown tool.")
            text = MemoryText.model_validate(params.arguments).text
            await asyncio.to_thread(memory.write, text)
            message, error = "Project memory saved.", False
        except Exception as exc:
            message, error = str(exc), True
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=message)], is_error=error
        )

    return Server("project_memory", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(memory: ProjectMemory) -> None:
    mcp = server(memory)
    async with stdio_server() as (read, write):
        await mcp.run(read, write, mcp.create_initialization_options())


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("A project memory file is required.")
    asyncio.run(serve(ProjectMemory(Path(sys.argv[1]))))


if __name__ == "__main__":
    main()
