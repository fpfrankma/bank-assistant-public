"""The same permission check, reached the way the agent reaches it: a real
server process, spoken to over the Model Context Protocol."""

from __future__ import annotations

import asyncio
import json
import sys

import pytest
from mcp import Client, StdioServerParameters

pytestmark = pytest.mark.db


def ask_server(tenant: str, calls: list[tuple[str, dict]]) -> tuple[list[str], list[tuple[bool, dict]]]:
    """Start a server for `tenant`, list its tools, make the calls, stop it."""

    async def session():
        launch = StdioServerParameters(
            command=sys.executable, args=["-m", "bankassist.mcp_server", "--tenant", tenant]
        )
        async with Client(launch) as client:
            tools = [tool.name for tool in (await client.list_tools()).tools]
            results = []
            for name, arguments in calls:
                reply = await client.call_tool(name, arguments)
                results.append((reply.is_error, json.loads(reply.content[0].text)))
            return tools, results

    return asyncio.run(session())


def test_over_mcp_a_bank_outside_the_callers_list_is_refused(reader) -> None:
    roa = {"metric": "return_on_assets"}
    tools, results = ask_server(
        "wisconsin_desk",
        [
            ("get_metric", {**roa, "certs": [20296]}),  # Johnson Bank, WI: allowed
            ("get_metric", {**roa, "certs": [27210]}),  # InterBank, OK: not allowed
            ("get_metric", {**roa, "certs": [27210], "tenant": "regional_desk"}),
        ],
    )
    assert tools == ["find_bank", "list_metrics", "get_metric", "search_guidance"]
    (allowed_error, allowed), (refused_error, refused), (sneaky_error, sneaky) = results
    assert allowed_error is False and allowed["values"][0]["value"] == "1.30"
    assert refused_error is True and refused["error"] == "permission_denied"
    assert sneaky_error is True and sneaky["error"] == "invalid_input"


def test_the_same_question_as_the_other_tenant_is_answered(reader) -> None:
    _, results = ask_server("regional_desk", [("get_metric", {"metric": "return_on_assets", "certs": [27210]})])
    is_error, result = results[0]
    assert is_error is False and result["values"][0]["value"] == "3.26"
