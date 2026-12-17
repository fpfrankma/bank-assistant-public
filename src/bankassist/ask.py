"""Ask one question from the command line.

    python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets?"

This is "the application": it decides who the caller is (--tenant), starts the
tool server for that caller, and runs the agent loop against the local model.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from typing import Any

from mcp import Client, StdioServerParameters

from bankassist import config
from bankassist.agent import AgentResult, run_agent
from bankassist.llm import LocalLlm


async def ask(question: str, tenant: str, llm: LocalLlm | None = None) -> AgentResult:
    llm = llm or LocalLlm()
    launch = StdioServerParameters(
        command=sys.executable, args=["-m", "bankassist.mcp_server", "--tenant", tenant]
    )
    async with Client(launch) as tools:
        specs = [
            {"type": "function", "function": {
                "name": tool.name, "description": tool.description, "parameters": tool.input_schema}}
            for tool in (await tools.list_tools()).tools
        ]

        async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            reply = await tools.call_tool(name, arguments)
            return json.loads(reply.content[0].text)

        system_prompt = config.SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
        return await run_agent(question, llm, call_tool, specs, system_prompt)


async def warm_up(llm: LocalLlm) -> float:
    """Make the server load the model, so loading is not counted against the time limit."""
    started = time.monotonic()
    await llm.chat([{"role": "user", "content": "Reply with the word ready."}], [], timeout_s=600)
    return time.monotonic() - started


async def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the bank-data assistant one question.")
    parser.add_argument("question")
    parser.add_argument("--tenant", required=True, help="who is asking, e.g. wisconsin_desk")
    parser.add_argument("--why", action="store_true", help="also print why an answer was refused, for the operator")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")  # passages contain curly quotes; a Windows console may not default to UTF-8
    llm = LocalLlm()
    loading = await warm_up(llm)
    result = await ask(args.question, args.tenant, llm)
    print(result.text)
    print(
        f"\n[{result.status}{'' if not result.reason else ': ' + result.reason}; "
        f"{result.steps} model calls, {len(result.tool_calls)} tool calls, "
        f"{result.prompt_tokens}+{result.completion_tokens} tokens, {result.seconds:.1f} s; "
        f"model warm-up {loading:.1f} s]"
    )
    if args.why and result.detail:
        print(f"[why: {result.detail}]")


if __name__ == "__main__":
    asyncio.run(main())
