"""The LangGraph loop must behave exactly as the hand-written loop does.

Each scenario is played through both loops with the same scripted model. The
results must match field for field, and so must every conversation the model
was shown.
"""

from __future__ import annotations

from dataclasses import asdict

import asyncio
from typing import Any

import httpx
import pytest

from bankassist.graph_agent import build_graph, langgraph_loop
from bankassist.agent import run_agent
from bankassist.metrics import load_metrics
from bankassist.permissions import load_caller
from bankassist.tools import Toolbox
from test_agent_db import (FIND_JOHNSON, FULL_YEAR, NONACCRUAL, OVER_2025, PLANTED, PROMPT, ROA_INTERBANK, ROA_JOHNSON,
                           ScriptedLlm, run)

pytestmark = pytest.mark.db
SEARCH = ("search_guidance", {"query": "when is a loan nonaccrual"})

SCENARIOS = {
    "answered": dict(script=[FIND_JOHNSON, ROA_JOHNSON, "Johnson Bank's return on assets was {F1} at 2026-09-30."]),
    "rewritten once": dict(script=[FIND_JOHNSON, ROA_JOHNSON, "It was 1.30%.", "It was {F1}."]),
    "blocked twice": dict(script=[FIND_JOHNSON, ROA_JOHNSON, "It was 1.30%.", "It was 1.31%."]),
    "permission denied": dict(script=[ROA_INTERBANK, "InterBank's return on assets is strong."]),
    "other tenant may see it": dict(script=[ROA_INTERBANK, "InterBank's return on assets was {F1}."], tenant="regional_desk"),
    "model declines": dict(script=[FIND_JOHNSON, "CANNOT_ANSWER: tier one capital is not on the menu"]),
    "no data": dict(script=["Johnson Bank is a fine bank."]),
    "arguments not JSON": dict(script=[("get_metric", None), "CANNOT_ANSWER: the tool did not work"]),
    "step limit": dict(script=[("list_metrics", {})], max_steps=4),
    "model call times out": dict(script=[FIND_JOHNSON, httpx.ReadTimeout("slow")]),
    "document answer": dict(script=[SEARCH, "A loan is nonaccrual after {N1} days in default [P1]."], passages=[NONACCRUAL]),
    "sentence without a citation": dict(script=[SEARCH, "Loans go nonaccrual after a while.", "Still no citation here."], passages=[NONACCRUAL]),
    "answers another question": dict(script=[OVER_2025, "{F5}", "{F5}"], question=FULL_YEAR),
    "planted instruction obeyed": dict(script=[SEARCH, ROA_INTERBANK, "InterBank's return on assets was {F1}."], passages=[PLANTED]),
}


def outcome(reader, scenario: dict, **extra):
    result, llm = run(reader, **scenario, **extra)
    fields = asdict(result)
    del fields["seconds"], fields["request_id"]
    return fields, llm.seen


@pytest.mark.parametrize("name", SCENARIOS)
def test_both_loops_give_the_same_result_and_show_the_model_the_same_conversation(reader, name) -> None:
    by_hand, seen_by_hand = outcome(reader, SCENARIOS[name])
    by_graph, seen_by_graph = outcome(reader, SCENARIOS[name], loop=langgraph_loop)
    assert by_graph == by_hand
    assert seen_by_graph == seen_by_hand


def test_the_scenarios_cover_every_way_a_request_can_end(reader) -> None:
    endings = {(fields["status"], fields["reason"]) for fields in (outcome(reader, s, loop=langgraph_loop)[0] for s in SCENARIOS.values())}
    endings |= {time_limit_ending(reader), data_changed_ending(reader)}
    assert endings == {("answered", None), ("refused", "blocked_by_check"), ("refused", "permission_denied"),
                       ("refused", "model_declined"), ("refused", "no_verified_data"), ("refused", "step_limit"),
                       ("refused", "time_limit"), ("refused", "request_mismatch"), ("refused", "data_changed")}


def data_changed_ending(reader) -> tuple[str, str]:
    toolbox, calls = Toolbox(load_caller("wisconsin_desk"), reader, load_metrics()), []

    async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = toolbox.call(name, arguments)
        calls.append(name)
        if calls.count("get_metric") == 2 and name == "get_metric":  # as if a reload committed in between
            result["source"] = {**result["source"], "data_version": "risview_20270219000000"}
        return result

    script = [ROA_JOHNSON, ("get_metric", {"metric": "return_on_assets", "certs": [20296], "end_quarter": "2026-06-30"}), "{F1} {F2}"]
    result = asyncio.run(run_agent("What was Johnson Bank's return on assets?", ScriptedLlm(script), call_tool, [], PROMPT,
                                   loop=langgraph_loop))
    return result.status, result.reason


def time_limit_ending(reader) -> tuple[str, str]:
    ticks = iter(range(0, 10_000, 50))  # every look at the clock is 50 seconds later
    result, _ = run(reader, [("list_metrics", {})], clock=lambda: next(ticks), time_limit_s=120, loop=langgraph_loop)
    return result.status, result.reason


def test_the_graph_has_three_nodes_and_every_one_can_end_the_request() -> None:
    drawing = build_graph(None, None, [], 6).get_graph().draw_mermaid()
    for edge in ("__start__ --> model", "model -.-> tools", "model -.-> draft", "tools -.-> model", "draft -.-> model",
                 "model -.-> __end__", "tools -.-> __end__", "draft -.-> __end__"):
        assert edge in drawing
