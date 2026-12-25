"""The three things that can happen in one turn of the agent loop.

    model_step   one model call
    tool_step    run the tools the model asked for
    draft_step   read a draft answer, then accept it, ask for a rewrite, or refuse

These say what happens in a step. They do not decide which step comes next:
that is the loop's job, written by hand in agent.py and with LangGraph in
graph_agent.py. Both loops use these same steps.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

import httpx

from bankassist.citation_check import CITATION
from bankassist.compose import body_lines, cited_passages, compose, footer
from bankassist.draft import Reading, read_draft
from bankassist.facts import FactBook
from bankassist.llm import LlmReply, ModelError
from bankassist.number_check import missing_from, numbers_in, numbers_in_results
from bankassist.request_check import read_request, wrong_operation, wrong_period
from bankassist.trace import Tracer

REFUSAL = "I can't answer that from data I can verify."
DECLINE_MARK = "CANNOT_ANSWER"
# What a refusal may say about why. These are fixed sentences chosen by code from what the tools
# returned. The model's own reason is kept for the trace and is never shown.
NO_BANK = "No bank with that name is among the banks this caller may see."
NO_PASSAGE = "No stored passage was relevant enough to answer this."
UNAVAILABLE = "A part of this assistant is not answering. Ask again later."
TOO_LONG = "The answer would be too long. Ask for fewer figures or quarters at a time."

ToolCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class Llm(Protocol):
    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout_s: float) -> LlmReply: ...


@dataclass
class AgentResult:
    status: str  # "answered" or "refused"
    text: str  # what the user is shown
    reason: str | None = None  # why it was refused, as a short code
    detail: str = ""  # the full reason, for logs; may quote what the model wrote, so it is never shown
    figures: list[dict[str, Any]] = field(default_factory=list)  # each figure stated: id, metric, banks, quarters, value
    passages: dict[str, str] = field(default_factory=dict)  # each passage cited: P1 -> stored passage id
    body: str = ""  # the answer without what is printed below it
    draft: str = ""  # what the model wrote, for the trace; none of its words are shown
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # name, arguments, ok
    steps: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    request_id: str = ""  # the id its trace is filed under


@dataclass
class Run:
    """What one request carries from step to step."""
    question: str
    messages: list[dict[str, Any]]
    time_limit_s: float
    clock: Callable[[], float]
    tracer: Tracer
    started: float
    book: FactBook = field(default_factory=FactBook)
    result: AgentResult = field(default_factory=lambda: AgentResult(status="refused", text=REFUSAL))
    lookups: list[tuple[str, str, bool]] = field(default_factory=list)  # each search: tool, words looked for, found anything
    redraft_used: bool = False
    period_told: bool = False  # the model was asked whether its figures are for the period the question means
    finished: bool = False  # set when the result is final: answered or refused

    def refuse(self, reason: str, detail: str = "", shown: str = "") -> None:
        """Refuse. `detail` goes to the log. Only `shown` and the fixed notes reach the user."""
        self.result.reason, self.result.detail = reason, detail
        self.result.text = " ".join([REFUSAL, *([shown] if shown else _notes(self.lookups))])
        self.result.seconds = self.clock() - self.started
        self.finished = True


def _notes(lookups: list[tuple[str, str, bool]]) -> list[str]:
    """What a refusal may say about the searches: a bank or passage that no search of this question found.

    A name that was not found and then found in other words ("Johnson Bank Racine", then "Johnson Bank") was
    found. Two names that share no such overlap are two banks, and the missing one is still reported."""
    def words(name: str) -> set[str]:
        return set(re.findall(r"\w+", name.lower()))

    found = [words(name) for tool, name, ok in lookups if tool == "find_bank" and ok]
    missing = [words(name) for tool, name, ok in lookups if tool == "find_bank" and not ok]
    notes = [NO_BANK] if any(not any(m <= f or f <= m for f in found) for m in missing) else []
    searches = [ok for tool, _, ok in lookups if tool == "search_guidance"]
    return notes + ([NO_PASSAGE] if searches and not any(searches) else [])


def start_run(question: str, system_prompt: str, time_limit_s: float, clock: Callable[[], float], tracer: Tracer) -> Run:
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": question}]
    return Run(question, messages, time_limit_s, clock, tracer, started=clock())


async def model_step(run: Run, llm: Llm, tool_specs: list[dict[str, Any]]) -> LlmReply | None:
    """One model call. Returns None if the time limit ended the request."""
    result = run.result
    remaining = run.time_limit_s - (run.clock() - run.started)
    limit = f"No answer within {run.time_limit_s:.0f} seconds."
    if remaining <= 0:
        run.refuse("time_limit", shown=limit)
        return None
    with run.tracer.span("model_call", step=result.steps + 1) as span:
        try:
            # wait_for as well: httpx applies its timeout to each read, and every streamed piece starts it again
            reply = await asyncio.wait_for(llm.chat(run.messages, tool_specs, timeout_s=remaining), remaining)
        except (httpx.TimeoutException, TimeoutError):
            span["timed_out"] = True
            result.steps += 1
            run.refuse("time_limit", shown=limit)
            return None
        except (httpx.HTTPError, ModelError, json.JSONDecodeError) as problem:  # the model server is down, or broke off
            span["error"] = type(problem).__name__
            run.refuse("unavailable", f"model server: {type(problem).__name__}: {problem}", shown=UNAVAILABLE)
            return None
        if run.clock() - run.started > run.time_limit_s:  # the reply came, but too late: the limit covers the answer
            span.update(late=True, prompt_tokens=reply.prompt_tokens, completion_tokens=reply.completion_tokens)
            _count(result, reply)
            run.refuse("time_limit", shown=limit)
            return None
        span.update(prompt_tokens=reply.prompt_tokens, completion_tokens=reply.completion_tokens,
                    first_token_ms=None if reply.first_token_s is None else round(reply.first_token_s * 1000, 1),
                    asked_for=[call.name for call in reply.tool_calls] or "draft")
    _count(result, reply)
    run.messages.append(reply.message)
    return reply


def _count(result: AgentResult, reply: LlmReply) -> None:
    result.steps += 1
    result.prompt_tokens += reply.prompt_tokens
    result.completion_tokens += reply.completion_tokens


async def tool_step(run: Run, reply: LlmReply, call_tool: ToolCaller) -> None:
    """Run each tool the model asked for, within the time limit. A permission refusal ends the request at once."""
    for call in reply.tool_calls:
        remaining = run.time_limit_s - (run.clock() - run.started)
        with run.tracer.span("tool_call", tool=call.name, arguments=call.arguments) as span:
            if call.arguments is None:
                outcome = {"ok": False, "error": "invalid_input", "message": "arguments were not valid JSON"}
            else:
                try:
                    if remaining <= 0:
                        raise TimeoutError
                    outcome = await asyncio.wait_for(call_tool(call.name, call.arguments), remaining)
                except TimeoutError:
                    span["timed_out"] = True
                    run.refuse("time_limit", shown=f"No answer within {run.time_limit_s:.0f} seconds.")
                    return
                except Exception as problem:  # the database, the embedding server or the tool server failed
                    span["error"] = type(problem).__name__
                    run.refuse("unavailable", f"{call.name}: {type(problem).__name__}: {problem}", shown=UNAVAILABLE)
                    return
            span.update(ok=bool(outcome.get("ok")), error=outcome.get("error"),
                        inside_tool_ms=outcome.pop("timing_ms", None),
                        passages=[[p["passage_id"], p["score"]] for p in outcome.get("passages", [])],
                        figures=len(outcome.get("values", [])))
        run.result.tool_calls.append({"name": call.name, "arguments": call.arguments, "ok": bool(outcome.get("ok"))})
        if outcome.get("error") == "permission_denied":
            # The tool's message is written by code and names no bank the caller did not name.
            run.refuse("permission_denied", outcome["message"], shown="This caller may not see that bank or document.")
            return
        looked_for = {"find_bank": ("name", "matches"), "search_guidance": ("query", "passages")}.get(call.name)
        if looked_for and outcome.get("ok"):
            asked, came = looked_for
            run.lookups.append((call.name, str(call.arguments.get(asked, "")), bool(outcome.get(came))))
        # What the model sees is the tool result as data, in a tool message.
        run.messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(run.book.add(call.name, outcome))})


def draft_step(run: Run, reply: LlmReply) -> None:
    """Read a draft. It is accepted, or sent back once for a rewrite, or refused."""
    result, book = run.result, run.book
    draft = reply.content.strip()
    result.draft = draft
    if reply.cut:  # the figures after the cut never arrived, so what is there is not the whole answer
        run.refuse("too_long", "the draft was cut off at the token limit", shown=TOO_LONG)
        return
    if DECLINE_MARK in draft:  # wherever it stands: a draft that also names an id still says it cannot answer
        run.refuse("model_declined", draft.split(DECLINE_MARK, 1)[1].strip(":}] "))
        return
    if not book.any_data:
        run.refuse("no_verified_data", "no tool returned data for this question")
        return
    # Each tool call reads one snapshot. Across tool calls, a reload in between could still mix two versions.
    data = {r["source"]["data_version"] for r in book.results if "source" in r}
    index = {r["index_version"] for r in book.results if "index_version" in r}
    if len(data) > 1 or len(index) > 1:
        run.refuse("data_changed", f"versions seen in one answer: {sorted(data | index)}",
                   shown="The data was reloaded while this question was being answered. Ask again.")
        return

    with run.tracer.span("checks") as span:
        reading = read_draft(draft, book)
        wrong_kind, other_period = _answers_another_question(run.question, reading, book)
        if run.period_told:
            other_period = None  # the period is a hint, given once; the model's second choice stands
        problem = "; ".join(reading.problems) or _final_check(reading, book) or wrong_kind or other_period
        span["problem"] = problem
    if problem is None:
        result.status, result.reason = "answered", None
        result.text = compose(reading, book)
        result.body = "\n".join(body_lines(reading, book))
        result.figures = [
            {"id": f.id, "metric": f.metric, "kind": f.kind, "certs": list(f.certs), "state": f.state,
             "quarters": list(f.quarters), "value": f.value}
            for f in (book.facts[fact_id] for fact_id in reading.figure_ids)
        ]
        result.passages = {pid: book.passages[pid]["passage_id"] for pid in cited_passages(reading)}
        result.seconds = run.clock() - run.started
        run.finished = True
    elif run.redraft_used and problem != other_period:
        run.refuse("request_mismatch" if problem == wrong_kind else "blocked_by_check", problem)
    else:
        run.redraft_used = True
        run.period_told = problem == other_period
        run.messages.append({"role": "user", "content": (
            f"Your draft was not accepted: {problem}. Rewrite it. Give each figure that answers the question by "
            "its id, such as {F1}, and each passage that answers it by its id, such as [P1]. Only ids that the "
            "tool results contain can be used. If no figure in the tool results answers the question as asked, "
            "call get_metric again for the quarter ends it asks about."
            + (" If your draft already answers the question as asked, give it again." if problem == other_period else "")
        )})


def _answers_another_question(question: str, reading, book: FactBook) -> tuple[str | None, str | None]:
    """(the figures are the wrong kind, the figures may be for another period): see request_check.py."""
    loaded = [r["loaded_quarter_ends"] for r in book.results if r.get("loaded_quarter_ends")]
    if not loaded or not reading.figure_ids:
        return None, None
    names = tuple({bank["name"] for r in book.results for bank in r.get("banks", [])})
    request = read_request(question, date.fromisoformat(loaded[-1]["first"]), date.fromisoformat(loaded[-1]["last"]), names)
    chosen = [book.facts[fid] for fid in reading.figure_ids]
    return wrong_operation(request, chosen), wrong_period(request, chosen)


def _final_check(reading: Reading, book: FactBook) -> str | None:
    """Hard rule 1, on the text that is about to be shown: every number in it must come from a tool result.

    A statement about a figure, and every line under the answer, may only hold numbers found in the tool
    results. A quotation must be, word for word, a passage the search returned. Code built this text, so
    a failure here means a fault in the code, and the answer is blocked all the same."""
    in_results = numbers_in_results(book.results)
    returned = {passage["text"] for result in book.results for passage in result.get("passages", [])}
    quoted = [book.passages[pid]["text"] for pid in reading.passage_ids]
    figures = [line for line in body_lines(reading, book) if not CITATION.search(line)]
    wrong = missing_from("\n".join(figures + footer(reading, book)), in_results)
    if wrong:
        return f"the final text contains numbers that are in no tool result: {wrong}"
    if any(text not in returned for text in quoted):
        return "a quotation is not word for word a passage the search returned"
    return None
