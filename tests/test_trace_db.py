"""Tracing: one id per request, one JSON line per step, and a report that explains a slow answer."""

from __future__ import annotations

import json

from bankassist.trace import Tracer, read
from bankassist.trace_report import explain, serving_numbers
from test_agent_db import FIND_JOHNSON, NONACCRUAL, ROA_JOHNSON, run

import pytest

pytestmark = pytest.mark.db
VERSIONS = {"model": "m@1", "prompt": "system_v3.txt@abc", "metric_definitions": "00da", "passage_index": "11a0"}


def traced(reader, tmp_path, script, **kwargs):
    tracer = Tracer(tmp_path / "trace.jsonl", {"tenant": "wisconsin_desk", "versions": VERSIONS})
    result, llm = run(reader, script, tracer=tracer, **kwargs)
    return result, llm, read(tmp_path / "trace.jsonl")


def test_every_step_of_a_request_is_one_line_under_one_id(reader, tmp_path) -> None:
    result, _, requests = traced(reader, tmp_path, [FIND_JOHNSON, ROA_JOHNSON, "It was {F1} at 2026-09-30."])
    assert list(requests) == [result.request_id]
    spans = requests[result.request_id]
    # Written in the order the steps ended. The request span ends last.
    assert [s["span"] for s in spans] == ["model_call", "tool_call", "model_call", "tool_call", "model_call", "checks", "request"]
    assert all(s["start"] <= s["end"] and s["ms"] >= 0 for s in spans)
    assert (spans[0]["prompt_tokens"], spans[0]["completion_tokens"], spans[0]["asked_for"]) == (100, 10, ["find_bank"])
    assert (spans[3]["tool"], spans[3]["arguments"]["certs"], spans[3]["ok"], spans[3]["figures"]) == ("get_metric", [20296], True, 1)
    assert spans[3]["inside_tool_ms"]["total"] >= 0
    assert spans[5]["problem"] is None


def test_the_request_line_carries_the_outcome_and_the_versions(reader, tmp_path) -> None:
    result, _, requests = traced(reader, tmp_path, [FIND_JOHNSON, ROA_JOHNSON, "It was {F1} at 2026-09-30."])
    request = requests[result.request_id][-1]
    assert (request["tenant"], request["status"], request["model_calls"], request["tool_calls"]) == ("wisconsin_desk", "answered", 3, 2)
    assert request["versions"] == VERSIONS
    assert request["figures"][0]["value"] == "1.30" and request["prompt_tokens"] == 300


def test_a_blocked_draft_and_the_passages_a_search_returned_are_in_the_trace(reader, tmp_path) -> None:
    script = [("search_guidance", {"query": "when is a loan nonaccrual"}), "Loans go nonaccrual after 90 days.", "Still 90 days."]
    result, _, requests = traced(reader, tmp_path, script, passages=[NONACCRUAL])
    spans = requests[result.request_id]
    search = next(s for s in spans if s["span"] == "tool_call")
    assert search["passages"] == [["guide#12", 7.5]]
    checks = [s for s in spans if s["span"] == "checks"]
    assert len(checks) == 2 and all("names no figure id and cites no passage" in c["problem"] for c in checks)
    assert spans[-1]["status"] == "refused" and spans[-1]["reason"] == "blocked_by_check"


def test_tool_timings_are_for_the_trace_and_never_reach_the_model(reader, tmp_path) -> None:
    _, llm, _ = traced(reader, tmp_path, [FIND_JOHNSON, ROA_JOHNSON, "It was {F1}."])
    assert "timing_ms" not in json.dumps(llm.seen[-1])


def spans_of(request_ms: float, steps: list[dict]) -> list[dict]:
    spans = [{"request_id": "r1", "seq": i + 2, "start": "2026-12-17T12:00:00.000", **step} for i, step in enumerate(steps)]
    return spans + [{"request_id": "r1", "seq": 1, "span": "request", "ms": request_ms, "tenant": "wisconsin_desk",
                     "start": "2026-12-17T12:00:00.000",
                     "status": "answered", "reason": None, "question": "When is a loan nonaccrual?", "versions": VERSIONS}]


SLOW = spans_of(10000.0, [
    {"span": "model_call", "step": 1, "ms": 900.0, "prompt_tokens": 1700, "completion_tokens": 20, "first_token_ms": 700.0, "asked_for": ["search_guidance"]},
    {"span": "tool_call", "tool": "search_guidance", "ms": 6500.0, "ok": True, "passages": [["guide#12", 7.5]],
     "inside_tool_ms": {"total": 6400.0, "keyword": 40.0, "embed_and_vector": 300.0, "rerank": 6060.0}},
    {"span": "model_call", "step": 2, "ms": 2500.0, "start": "2026-12-17T12:00:07.400", "prompt_tokens": 2300, "completion_tokens": 60, "first_token_ms": 1000.0, "asked_for": "draft"},
    {"span": "checks", "ms": 2.0, "problem": None},
])


def test_a_slow_answer_is_explained_step_by_step() -> None:
    lines = explain(SLOW)
    assert "10.0 s" in lines[0]
    search = next(line for line in lines if "search_guidance" in line and "tool" in line)
    assert "6.50 s" in search and "65%" in search and "rerank 6060 ms" in search and "guide#12" in search
    assert "between steps" in lines[-2] and "0.10 s" in lines[-2]  # 10,000 - 9,902 ms
    assert "prompt system_v3.txt@abc" in lines[-1]


def test_serving_numbers_come_from_the_spans() -> None:
    lines = serving_numbers({"r1": SLOW})
    assert lines[0] == "1 requests, 2 model calls"
    assert "(1 drafts): median 1.00 s" in lines[2]  # first token of the one written reply
    # The draft's model call started 7.4 s into the request and its first token came 1.0 s later.
    assert "(1 answers): median 8.4 s" in lines[3]
    assert "ask for a tool (1 calls): median 0.90 s" in lines[4]
    # A tool call arrives in one piece, so speed is measured on the draft only: 60 tokens in 2.5 - 1.0 s.
    assert "median 40 tokens per second" in lines[5]
    assert "model calls 34%, tool calls 65%" in lines[6]


def test_the_95th_percentile_is_never_under_the_median() -> None:
    fast, slow = ([{**span, "ms": ms} if span["span"] == "request" else span for span in SLOW] for ms in (10000.0, 50000.0))
    assert "median 30.0 s, 95th percentile 50.0 s, longest 50.0 s" in serving_numbers({"r1": fast, "r2": slow})[1]


def test_a_call_over_the_time_limit_is_named_and_counted() -> None:
    spans = spans_of(120000.0, [{"span": "model_call", "step": 1, "ms": 119000.0, "timed_out": True}])
    assert "ran into the time limit" in explain(spans)[2]
    assert serving_numbers({"r1": spans})[0] == "1 requests, 0 model calls, 1 more over the time limit"
