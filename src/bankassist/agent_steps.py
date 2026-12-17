"""The three things that can happen in one turn of the agent loop.

    model_step   one model call
    tool_step    run the tools the model asked for
    draft_step   read a draft answer, then accept it, ask for a rewrite, or refuse

These say what happens in a step. They do not decide which step comes next:
that is the loop's job, written by hand in agent.py and with LangGraph in
graph_agent.py. Both loops use these same steps.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

import httpx

from bankassist.citation_check import CITATION
from bankassist.compose import body_lines, cited_passages, compose, footer
from bankassist.draft import Reading, read_draft
from bankassist.facts import FactBook
from bankassist.llm import LlmReply
from bankassist.number_check import missing_from, numbers_in, numbers_in_results
from bankassist.trace import Tracer

REFUSAL = "I can't answer that from data I can verify."
DECLINE_MARK = "CANNOT_ANSWER"
# What a refusal may say about why. These are fixed sentences chosen by code from what the tools
# returned. The model's own reason is kept for the trace and is never shown.
NO_BANK = "No bank with that name is among the banks this caller may see."
NO_PASSAGE = "No stored passage was relevant enough to answer this."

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
    draft: str = ""  # what the model wrote, for the trace; only its document claims are shown
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # name, arguments, ok
    steps: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    request_id: str = ""  # the id its trace is filed under


@dataclass
class Run:
    """What one request carries from step to step."""
    messages: list[dict[str, Any]]
    time_limit_s: float
    clock: Callable[[], float]
    tracer: Tracer
    started: float
    book: FactBook = field(default_factory=FactBook)
    result: AgentResult = field(default_factory=lambda: AgentResult(status="refused", text=REFUSAL))
    notes: list[str] = field(default_factory=list)  # fixed sentences a refusal may show
    redraft_used: bool = False
    finished: bool = False  # set when the result is final: answered or refused

    def refuse(self, reason: str, detail: str = "", shown: str = "") -> None:
        """Refuse. `detail` goes to the log. Only `shown` and the fixed notes reach the user."""
        self.result.reason, self.result.detail = reason, detail
        self.result.text = " ".join([REFUSAL, *([shown] if shown else self.notes)])
        self.result.seconds = self.clock() - self.started
        self.finished = True


def start_run(question: str, system_prompt: str, time_limit_s: float, clock: Callable[[], float], tracer: Tracer) -> Run:
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": question}]
    return Run(messages, time_limit_s, clock, tracer, started=clock())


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
            reply = await llm.chat(run.messages, tool_specs, timeout_s=remaining)
        except httpx.TimeoutException:
            span["timed_out"] = True
            run.refuse("time_limit", shown=limit)
            return None
        span.update(prompt_tokens=reply.prompt_tokens, completion_tokens=reply.completion_tokens,
                    first_token_ms=None if reply.first_token_s is None else round(reply.first_token_s * 1000, 1),
                    asked_for=[call.name for call in reply.tool_calls] or "draft")
    result.steps += 1
    result.prompt_tokens += reply.prompt_tokens
    result.completion_tokens += reply.completion_tokens
    run.messages.append(reply.message)
    return reply


async def tool_step(run: Run, reply: LlmReply, call_tool: ToolCaller) -> None:
    """Run each tool the model asked for. A permission refusal ends the request at once."""
    for call in reply.tool_calls:
        with run.tracer.span("tool_call", tool=call.name, arguments=call.arguments) as span:
            if call.arguments is None:
                outcome = {"ok": False, "error": "invalid_input", "message": "arguments were not valid JSON"}
            else:
                outcome = await call_tool(call.name, call.arguments)
            span.update(ok=bool(outcome.get("ok")), error=outcome.get("error"),
                        inside_tool_ms=outcome.pop("timing_ms", None),
                        passages=[[p["passage_id"], p["score"]] for p in outcome.get("passages", [])],
                        figures=len(outcome.get("values", [])))
        run.result.tool_calls.append({"name": call.name, "arguments": call.arguments, "ok": bool(outcome.get("ok"))})
        if outcome.get("error") == "permission_denied":
            # The tool's message is written by code and names no bank the caller did not name.
            run.refuse("permission_denied", outcome["message"], shown="This caller may not see that bank or document.")
            return
        note = {"find_bank": NO_BANK if outcome.get("matches") == [] else None,
                "search_guidance": NO_PASSAGE if outcome.get("passages") == [] else None}.get(call.name)
        if note and note not in run.notes:
            run.notes.append(note)
        # What the model sees is the tool result as data, in a tool message.
        run.messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(run.book.add(call.name, outcome))})


def draft_step(run: Run, reply: LlmReply) -> None:
    """Read a draft. It is accepted, or sent back once for a rewrite, or refused."""
    result, book = run.result, run.book
    draft = reply.content.strip()
    result.draft = draft
    if draft.lstrip("{[ ").startswith(DECLINE_MARK):  # the model sometimes wraps it in a brace
        run.refuse("model_declined", draft.split(DECLINE_MARK, 1)[1].strip(":}] "))
        return
    if not book.any_data:
        run.refuse("no_verified_data", "no tool returned data for this question")
        return

    with run.tracer.span("checks") as span:
        reading = read_draft(draft, book)
        problem = "; ".join(reading.problems) or _final_check(reading, book)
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
    elif run.redraft_used:
        run.refuse("blocked_by_check", problem)
    else:
        run.redraft_used = True
        run.messages.append({"role": "user", "content": (
            f"Your draft was not accepted: {problem}. Rewrite it. For figures, reply with their ids only, "
            "such as {F1}. For a sentence about a passage, end it with that passage's id in square brackets, "
            "use the ids in curly braces for any number from the passage, and type no digits yourself."
        )})


def _final_check(reading: Reading, book: FactBook) -> str | None:
    """Hard rule 1, on the text that is about to be shown: every number in it must come from a tool result.

    A statement about a figure may only hold numbers found in the tool results. A document claim may
    only hold numbers found in a passage it cites. What is printed under the answer is checked too. Code built this text, so a failure here means a
    fault in the code, and the answer is blocked all the same."""
    in_results = numbers_in_results(book.results)
    wrong: list[str] = []
    for line in body_lines(reading, book):
        cited = [book.passages[pid] for pid in CITATION.findall(line) if pid in book.passages]
        known = set(numbers_in(" ".join(p["text"] + " " + p["document"]["title"] for p in cited))) if cited else in_results
        wrong += missing_from(line, known)
    wrong += missing_from("\n".join(footer(reading, book)), in_results)  # definitions, sources and quoted passages
    return f"the final text contains numbers that are in no tool result: {wrong}" if wrong else None
