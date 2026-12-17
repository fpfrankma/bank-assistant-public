"""The three things that can happen in one turn of the agent loop.

    model_step   one model call
    tool_step    run the tools the model asked for
    draft_step   check a draft answer, then accept it, ask for a rewrite, or refuse

These say what happens in a step. They do not decide which step comes next:
that is the loop's job, written by hand in agent.py and with LangGraph in
graph_agent.py. Both loops use these same steps.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

import httpx

from bankassist.citation_check import citations_in, misplaced_numbers, passage_numbers_in, tidy, uncited_sentences
from bankassist.compose import compose, placeholders_in
from bankassist.facts import FactBook
from bankassist.llm import LlmReply
from bankassist.number_check import iso_dates, typed_numbers, unverified_numbers
from bankassist.trace import Tracer

REFUSAL = "I can't answer that from data I can verify."
DECLINE_MARK = "CANNOT_ANSWER"

ToolCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class Llm(Protocol):
    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout_s: float) -> LlmReply: ...


@dataclass
class AgentResult:
    status: str  # "answered" or "refused"
    text: str  # what the user is shown
    reason: str | None = None  # why it was refused, as a short code
    detail: str = ""  # the full reason, for logs; may quote what the model wrote
    facts_used: list[str] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)  # each figure used: metric, banks, quarters, value
    passages_cited: list[str] = field(default_factory=list)  # stored passage ids, e.g. "ffiec-rc-n#12"
    body: str = ""  # the answer without the footer: the model's sentences with figures put in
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
    redraft_used: bool = False
    finished: bool = False  # set when the result is final: answered or refused

    def refuse(self, reason: str, detail: str = "", show: bool = True) -> None:
        self.result.reason, self.result.detail = reason, detail
        self.result.text = f"{REFUSAL} ({detail})" if detail and show else REFUSAL
        self.result.seconds = self.clock() - self.started
        self.finished = True


def start_run(question: str, system_prompt: str, time_limit_s: float, clock: Callable[[], float], tracer: Tracer) -> Run:
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": question}]
    return Run(messages, time_limit_s, clock, tracer, started=clock())


async def model_step(run: Run, llm: Llm, tool_specs: list[dict[str, Any]]) -> LlmReply | None:
    """One model call. Returns None if the time limit ended the request."""
    result = run.result
    remaining = run.time_limit_s - (run.clock() - run.started)
    if remaining <= 0:
        run.refuse("time_limit", f"no answer within {run.time_limit_s:.0f} seconds")
        return None
    with run.tracer.span("model_call", step=result.steps + 1) as span:
        try:
            reply = await llm.chat(run.messages, tool_specs, timeout_s=remaining)
        except httpx.TimeoutException:
            span["timed_out"] = True
            run.refuse("time_limit", f"no answer within {run.time_limit_s:.0f} seconds")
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
            run.refuse("permission_denied", outcome["message"])
            return
        # What the model sees is the tool result as data, in a tool message.
        run.messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(run.book.add(call.name, outcome))})


def draft_step(run: Run, reply: LlmReply) -> None:
    """Check a draft. It is accepted, or sent back once for a rewrite, or refused."""
    result, book = run.result, run.book
    draft = iso_dates(tidy(reply.content.strip()))
    if draft.startswith(DECLINE_MARK):
        reason = draft[len(DECLINE_MARK):].lstrip(": ").strip()
        # The model's reason is shown only if it contains no number of its own.
        run.refuse("model_declined", reason, show=not typed_numbers(reason, book.results))
        return
    if not book.any_data:
        run.refuse("no_verified_data", "no tool returned data for this question")
        return

    with run.tracer.span("checks") as span:
        problem = _check(draft, book)
        span["problem"] = problem
    if problem is None:
        result.status, result.reason = "answered", None
        result.text = compose(draft, book)
        result.body = result.text.split("\n\nFigures\n")[0].split("\n\nPassages\n")[0]
        result.facts_used = placeholders_in(draft)
        result.figures = [
            {"id": f.id, "metric": f.metric, "kind": f.kind, "certs": list(f.certs), "state": f.state,
             "quarters": list(f.quarters), "value": f.value}
            for f in (book.facts[fact_id] for fact_id in result.facts_used)
        ]
        result.passages_cited = [book.passages[p]["passage_id"] for p in citations_in(draft)]
        result.seconds = run.clock() - run.started
        run.finished = True
    elif run.redraft_used:
        # The detail quotes the blocked numbers, so it goes to the log and not to the user.
        run.refuse("blocked_by_check", problem, show=False)
    else:
        run.redraft_used = True
        run.messages.append({"role": "user", "content": (
            f"Your draft was not accepted: {problem}. Rewrite it. Use the ids in curly braces "
            "for every figure and for every number from a passage, end every sentence taken from a "
            "passage with that passage's id in square brackets, and type no digits yourself."
        )})


def _check(draft: str, book: FactBook) -> str | None:
    """The post-checks. Returns everything that is wrong, or None if the draft may be shown.

        1. every id the draft uses exists
        2. every sentence points at a figure or a passage     (no citation, no claim)
        3. a number taken from a passage sits in a sentence that cites that passage
        4. the model typed no number itself
        5. every number in the final text is found in a tool result
    """
    unknown = [fact_id for fact_id in placeholders_in(draft) if fact_id not in book.facts]
    unknown += [passage_id for passage_id in citations_in(draft) if passage_id not in book.passages]
    unknown += [number_id for number_id in passage_numbers_in(draft) if number_id not in book.numbers]
    if unknown:
        return f"it refers to ids that do not exist: {unknown}"
    problems = []
    uncited = uncited_sentences(draft)
    if uncited:
        problems.append(f"these sentences point at no figure and no passage: {uncited}")
    misplaced = misplaced_numbers(draft, {nid: pid for nid, (pid, _) in book.numbers.items()})
    if misplaced:
        problems.append(f"these number ids are used in a sentence that does not cite their passage: {misplaced}")
    typed = typed_numbers(draft, book.results)
    if typed:
        problems.append(f"it contains numbers typed by the model: {typed}")
    if not problems:
        leftover = unverified_numbers(compose(draft, book), book.results)
        if leftover:
            problems.append(f"the final text contains numbers found in no tool result: {leftover}")
    return "; ".join(problems) or None
