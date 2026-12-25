"""What one step does when something around the model fails. No database, no model."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from bankassist.agent import REFUSAL, AgentResult, run_agent
from bankassist.agent_steps import NO_BANK, NO_PASSAGE, TOO_LONG, UNAVAILABLE
from bankassist.llm import LlmReply, ModelError, ToolCall
from bankassist.trace import Tracer
from bankassist.trace_report import explain


def ask(script: list[Any], tool: Any = None, tracer: Tracer | None = None, **limits) -> AgentResult:
    """Run the loop. A tuple is a tool call, a string a draft, an LlmReply itself, an exception a failure."""
    left = list(script)

    class Model:
        async def chat(self, messages, tools, timeout_s) -> LlmReply:
            step = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(step, Exception):
                raise step
            if isinstance(step, tuple):
                return LlmReply({"role": "assistant", "content": ""}, "", [ToolCall("c", *step)])
            return step if isinstance(step, LlmReply) else LlmReply({"role": "assistant", "content": step}, step)

    async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await tool(name, arguments)

    return asyncio.run(run_agent("What was Johnson Bank's return on assets?", Model(), call_tool, [], "", tracer=tracer, **limits))


def finds(*names: str):
    """A find_bank that knows these names, and a search that finds nothing."""
    async def tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "search_guidance":
            return {"ok": True, "passages": []}
        return {"ok": True, "matches": [{"name": n, "cert": 1} for n in names if arguments["name"].lower() in n.lower()]}
    return tool


@pytest.mark.parametrize("failure", [
    httpx.ConnectError("refused"), httpx.RemoteProtocolError("closed"), ModelError("out of memory"), json.JSONDecodeError("bad", "", 0),
    httpx.HTTPStatusError("500", request=httpx.Request("POST", "http://localhost"), response=httpx.Response(500))])
def test_a_model_server_that_fails_gives_the_fixed_refusal(failure: Exception) -> None:
    result = ask([failure])
    assert (result.status, result.reason) == ("refused", "unavailable")
    assert result.text == f"{REFUSAL} {UNAVAILABLE}"
    assert type(failure).__name__ in result.detail


def test_a_tool_that_breaks_gives_the_fixed_refusal_and_shows_none_of_the_error() -> None:
    async def broken(name, arguments):
        raise RuntimeError("connection to server at 10.0.0.5 lost")
    result = ask([("find_bank", {"name": "Johnson Bank"})], broken)
    assert result.reason == "unavailable" and "10.0.0.5" in result.detail
    assert result.text == f"{REFUSAL} {UNAVAILABLE}"


def test_a_tool_that_never_returns_is_stopped_at_the_time_limit() -> None:
    async def stuck(name, arguments):
        await asyncio.sleep(60)
    result = ask([("find_bank", {"name": "Johnson Bank"})], stuck, time_limit_s=0.2)
    assert result.reason == "time_limit" and result.seconds < 5


def test_no_tool_starts_once_the_time_is_up() -> None:
    now, asked = [0.0], []

    async def slow(name, arguments):
        asked.append(name)
        now[0] += 200
        return {"ok": True, "matches": []}
    two = LlmReply({"role": "assistant", "content": ""}, "", [ToolCall("a", "find_bank", {"name": "A"}), ToolCall("b", "find_bank", {"name": "B"})])
    result = ask([two], slow, time_limit_s=120, clock=lambda: now[0])
    assert result.reason == "time_limit" and asked == ["find_bank"]


def test_a_draft_cut_off_at_the_token_limit_is_not_an_answer() -> None:
    cut = LlmReply({"role": "assistant", "content": "{F1} {F2"}, "{F1} {F2", cut=True)
    result = ask([cut])
    assert result.reason == "too_long" and result.text == f"{REFUSAL} {TOO_LONG}"


@pytest.mark.parametrize("names, notes", [
    (["Johnson Bank Racine", "Johnson Bank"], []),  # found in other words: it was found
    (["Johnson Bank", "Johnson Bank Racine"], []),
    (["Johnson Bank", "Lakeside Trust"], [NO_BANK]),  # two banks, one of them unknown
    (["Lakeside Trust"], [NO_BANK]),
])
def test_a_refusal_names_a_missing_bank_only_if_no_search_found_it(names: list[str], notes: list[str]) -> None:
    result = ask([*[("find_bank", {"name": name}) for name in names], "CANNOT_ANSWER: no such metric"], finds("Johnson Bank, Racine"))
    assert result.reason == "model_declined"
    assert result.text == " ".join([REFUSAL, *notes])


def test_a_search_without_passages_is_named() -> None:
    result = ask([("search_guidance", {"query": "x"}), "CANNOT_ANSWER"], finds())
    assert result.text == f"{REFUSAL} {NO_PASSAGE}"


def test_a_request_that_ended_in_an_exception_can_still_be_read(tmp_path) -> None:
    file = tmp_path / "trace.jsonl"
    with pytest.raises(KeyboardInterrupt):
        class Stops:
            async def chat(self, *a, **k):
                raise KeyboardInterrupt
        asyncio.run(run_agent("q", Stops(), None, [], "", tracer=Tracer(file, {"tenant": "t"})))
    spans = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    assert "ended in an error" in explain(spans)[0]
