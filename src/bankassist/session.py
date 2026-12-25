"""Start the tool server for one caller and hand back what the agent loop needs.

The application decides who the caller is (the tenant name) and starts a tool
server for that caller. The model is given the tools' descriptions and a
function that calls them; it is never given the tenant.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment

from bankassist.agent import ToolCaller


MODEL_CACHE = ("HF_HOME", "HF_HUB_CACHE", "XDG_CACHE_HOME")


def server_environment() -> dict[str, str]:
    """The environment the tool server starts with.

    The MCP client gives a server only a minimal environment (PATH and the like), so
    this project's own settings (BANK_*, see config.py) did not reach the tools: with
    BANK_READER_DSN set, the evaluator marked answers against one database while the
    tools answered from another (found 2026-12-19). They are passed on, and so is where the
    Hugging Face cache is, so the server finds the re-ranker that was downloaded; nothing else is."""
    return {**get_default_environment(),
            **{key: value for key, value in os.environ.items() if key.startswith("BANK_") or key in MODEL_CACHE}}


def tool_result(text: str) -> dict[str, Any]:
    """A tool's own answer, a refusal included, is an object with `ok`. Anything else means the tool broke.
    (The server marks refusals as errors too, so its error flag does not tell the two apart.)"""
    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        result = None
    if not isinstance(result, dict) or "ok" not in result:
        raise RuntimeError(text or "the tool server sent nothing")
    return result


@asynccontextmanager
async def tool_session(tenant: str) -> AsyncIterator[tuple[list[dict[str, Any]], ToolCaller]]:
    launch = StdioServerParameters(command=sys.executable, args=["-m", "bankassist.mcp_server", "--tenant", tenant],
                                   env=server_environment())
    async with Client(launch) as tools:
        specs = [
            {"type": "function", "function": {
                "name": tool.name, "description": tool.description, "parameters": tool.input_schema}}
            for tool in (await tools.list_tools()).tools
        ]

        async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            reply = await tools.call_tool(name, arguments)
            return tool_result(reply.content[0].text if reply.content else "")

        yield specs, call_tool
