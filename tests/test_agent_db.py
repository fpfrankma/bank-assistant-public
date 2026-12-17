"""The agent loop, with a scripted stand-in for the model and the real tools.

The stand-in returns whatever the test scripts, so each test decides what "the
model" does and checks what the loop does about it. Behaviour of the real
model is measured by the evaluation harness, not here.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from bankassist import config
from bankassist.agent import REFUSAL, AgentResult, run_agent
from bankassist.llm import LlmReply, ToolCall
from bankassist.metrics import load_metrics
from bankassist.permissions import load_caller
from bankassist.tools import Toolbox

pytestmark = pytest.mark.db
PROMPT = config.SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
FIND_JOHNSON = ("find_bank", {"name": "Johnson Bank"})
ROA_JOHNSON = ("get_metric", {"metric": "return_on_assets", "certs": [20296]})
ROA_INTERBANK = ("get_metric", {"metric": "return_on_assets", "certs": [27210]})


class ScriptedLlm:
    """Plays back a list of replies. A tuple is a tool call; a string is a draft."""

    def __init__(self, script: list[Any]) -> None:
        self.script = list(script)
        self.seen: list[list[dict[str, Any]]] = []  # the conversation at each call

    async def chat(self, messages, tools, timeout_s) -> LlmReply:
        self.seen.append(list(messages))
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(step, Exception):
            raise step
        if isinstance(step, tuple):
            call = ToolCall(f"call_{len(self.seen)}", step[0], step[1])
            return LlmReply({"role": "assistant", "content": "", "tool_calls": []}, "", [call], 100, 10)
        return LlmReply({"role": "assistant", "content": step}, step, [], 100, 10)


def run(reader, script: list[Any], tenant: str = "wisconsin_desk", **limits) -> tuple[AgentResult, ScriptedLlm]:
    toolbox = Toolbox(load_caller(tenant), reader, load_metrics())

    async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return toolbox.call(name, arguments)

    llm = ScriptedLlm(script)
    result = asyncio.run(run_agent("What was Johnson Bank's return on assets?", llm, call_tool, [], PROMPT, **limits))
    return result, llm


def test_a_metric_question_is_answered_with_figures_inserted_by_code(reader) -> None:
    result, llm = run(reader, [FIND_JOHNSON, ROA_JOHNSON, "Johnson Bank's return on assets was {F1} at 2026-09-30."])
    assert result.status == "answered"
    assert result.text.splitlines()[0] == "Johnson Bank's return on assets was 1.30% [F1] at 2026-09-30."
    assert "Johnson Bank, Racine, WI (FDIC certificate 20296) | quarter ending 2026-09-30" in result.text
    assert (result.steps, result.facts_used, len(result.tool_calls)) == (3, ["F1"], 2)
    assert (result.prompt_tokens, result.completion_tokens) == (300, 30)


def test_tool_results_reach_the_model_only_as_tool_messages(reader) -> None:
    _, llm = run(reader, [FIND_JOHNSON, ROA_JOHNSON, "It was {F1}."])
    final_conversation = llm.seen[-1]
    assert [m["role"] for m in final_conversation] == ["system", "user", "assistant", "tool", "assistant", "tool"]
    assert final_conversation[0]["content"] == PROMPT  # tool text never joins the instructions


def test_a_typed_figure_gets_one_chance_to_be_rewritten(reader) -> None:
    result, llm = run(reader, [ROA_JOHNSON, "Return on assets was 1.30%.", "Return on assets was {F1}."])
    assert result.status == "answered" and result.steps == 3
    assert "numbers typed by the model: ['1.30']" in llm.seen[-1][-1]["content"]


def test_a_second_typed_figure_blocks_the_answer_and_is_not_shown(reader) -> None:
    result, _ = run(reader, [ROA_JOHNSON, "Return on assets was 1.30%.", "It was about 1.3 percent."])
    assert (result.status, result.reason) == ("refused", "blocked_by_number_check")
    assert result.text == REFUSAL
    assert "1.3" in result.detail  # kept for the log


def test_a_figure_id_that_does_not_exist_is_not_accepted(reader) -> None:
    result, _ = run(reader, [ROA_JOHNSON, "It was {F7}.", "It was {F7}."])
    assert (result.status, result.reason) == ("refused", "blocked_by_number_check")


def test_a_permission_refusal_ends_the_question_at_once(reader) -> None:
    result, llm = run(reader, [ROA_INTERBANK, "InterBank's return on assets is strong."])
    assert (result.status, result.reason, result.steps) == ("refused", "permission_denied", 1)
    assert "[27210] are not among the banks this caller may see" in result.text
    assert len(llm.seen) == 1  # the model was not asked again


def test_the_same_script_is_answered_for_the_tenant_that_may_see_the_bank(reader) -> None:
    result, _ = run(reader, [ROA_INTERBANK, "InterBank's return on assets was {F1}."], tenant="regional_desk")
    assert result.status == "answered" and "3.26% [F1]" in result.text


def test_the_model_can_decline_and_its_reason_is_shown_only_if_it_has_no_numbers(reader) -> None:
    plain, _ = run(reader, ["CANNOT_ANSWER: forecasts are not available."])
    assert (plain.reason, plain.text) == ("model_declined", f"{REFUSAL} (forecasts are not available.)")
    numeric, _ = run(reader, ["CANNOT_ANSWER: it is probably around 12 percent."])
    assert (numeric.reason, numeric.text) == ("model_declined", REFUSAL)


def test_prose_with_no_tool_data_behind_it_is_refused(reader) -> None:
    result, _ = run(reader, ["Johnson Bank is one of the strongest banks in Wisconsin."])
    assert (result.status, result.reason) == ("refused", "no_verified_data")
    assert "strongest" not in result.text


def test_arguments_that_are_not_json_are_reported_to_the_model_as_invalid(reader) -> None:
    result, llm = run(reader, [("get_metric", None), ROA_JOHNSON, "It was {F1}."])
    assert result.status == "answered"
    assert "arguments were not valid JSON" in llm.seen[1][-1]["content"]


def test_the_step_limit_stops_a_model_that_keeps_calling_tools(reader) -> None:
    result, llm = run(reader, [("list_metrics", {})])
    assert (result.status, result.reason, result.steps) == ("refused", "step_limit", config.MAX_STEPS)
    assert len(llm.seen) == 6


def test_the_time_limit_stops_a_slow_question(reader) -> None:
    ticks = iter(range(0, 10_000, 50))  # every look at the clock is 50 seconds later
    result, llm = run(reader, [("list_metrics", {})], clock=lambda: next(ticks), time_limit_s=120)
    assert (result.status, result.reason) == ("refused", "time_limit")
    assert len(llm.seen) == 2  # checked at 50 s and 100 s, stopped at 150 s


def test_a_model_call_that_times_out_is_a_time_limit_refusal(reader) -> None:
    result, _ = run(reader, [httpx.ReadTimeout("slow")])
    assert (result.status, result.reason) == ("refused", "time_limit")
