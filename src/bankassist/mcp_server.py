"""Expose the Toolbox over the Model Context Protocol (stdio).

The application starts one server per caller:

    python -m bankassist.mcp_server --tenant wisconsin_desk

The tenant is fixed for the life of the process. This file only translates
between MCP messages and `Toolbox.call`; the checks live in tools.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

import psycopg
from mcp import stdio_server, types
from mcp.server.lowlevel import Server

from bankassist import config
from bankassist.metrics import load_metrics
from bankassist.embed import Embedder
from bankassist.permissions import load_caller
from bankassist.rerank import Reranker
from bankassist.retrieval import Retriever
from bankassist.tools import Toolbox


def build_server(toolbox: Toolbox) -> Server:
    async def list_tools(context: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(name=name, description=spec["description"], input_schema=spec["input_schema"])
                for name, spec in toolbox.schemas.items()
            ]
        )

    async def call_tool(context: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        result = toolbox.call(params.name, params.arguments or {})
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(result))],
            is_error=not result["ok"],
        )

    return Server("bank-assistant-tools", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(tenant: str) -> None:
    caller = load_caller(tenant)  # stops here if the tenant is not defined
    # The tenant's own role: the database returns only this tenant's banks and documents,
    # under the checks in code. A fault in one still leaves the other.
    with psycopg.connect(config.tenant_dsn(tenant), autocommit=True) as conn:
        reranker = Reranker()
        reranker.load_in_background()  # 6 to 9 s; done while the model is still deciding which tool to call
        retriever = Retriever(conn, Embedder(), reranker)
        server = build_server(Toolbox(caller, conn, load_metrics(), retriever))
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bank-data tools over MCP, for one tenant.")
    parser.add_argument("--tenant", required=True)
    asyncio.run(serve(parser.parse_args().tenant))
