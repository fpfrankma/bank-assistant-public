"""Ask one question from the command line.

    python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets?"

This is "the application": it decides who the caller is (--tenant), starts the
tool server for that caller, and runs the agent loop against the local model.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

import psycopg

from bankassist import config
from bankassist.agent import AgentResult, run_agent
from bankassist.llm import LocalLlm
from bankassist.session import tool_session
from bankassist.trace import Tracer, todays_file
from bankassist.versions import current_versions, loop_named


async def ask(question: str, tenant: str, llm: LocalLlm | None = None, loop: str = "hand") -> AgentResult:
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        versions = current_versions(conn, loop)
    tracer = Tracer(todays_file(), {"tenant": tenant, "versions": versions})
    async with tool_session(tenant) as (specs, call_tool):
        system_prompt = config.SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
        return await run_agent(question, llm or LocalLlm(), call_tool, specs, system_prompt, tracer=tracer, loop=loop_named(loop))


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
    parser.add_argument("--loop", choices=["hand", "langgraph"], default="hand", help="which agent loop to use")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")  # passages contain curly quotes; a Windows console may not default to UTF-8
    llm = LocalLlm()
    loading = await warm_up(llm)
    result = await ask(args.question, args.tenant, llm, args.loop)
    print(result.text)
    print(
        f"\n[{result.status}{'' if not result.reason else ': ' + result.reason}; "
        f"{result.steps} model calls, {len(result.tool_calls)} tool calls, "
        f"{result.prompt_tokens}+{result.completion_tokens} tokens, {result.seconds:.1f} s; "
        f"model warm-up {loading:.1f} s; trace {result.request_id}]"
    )
    if args.why and result.detail:
        print(f"[why: {result.detail}]")


if __name__ == "__main__":
    asyncio.run(main())
