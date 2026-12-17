"""Start the tool server for one caller and hand back what the agent loop needs.

The application decides who the caller is (the tenant name) and starts a tool
server for that caller. The model is given the tools' descriptions and a
function that calls them; it is never given the tenant.
"""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from mcp import Client, StdioServerParameters

from bankassist.agent import ToolCaller


@asynccontextmanager
async def tool_session(tenant: str) -> AsyncIterator[tuple[list[dict[str, Any]], ToolCaller]]:
    launch = StdioServerParameters(command=sys.executable, args=["-m", "bankassist.mcp_server", "--tenant", tenant])
    async with Client(launch) as tools:
        specs = [
            {"type": "function", "function": {
                "name": tool.name, "description": tool.description, "parameters": tool.input_schema}}
            for tool in (await tools.list_tools()).tools
        ]

        async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            reply = await tools.call_tool(name, arguments)
            return json.loads(reply.content[0].text)

        yield specs, call_tool
