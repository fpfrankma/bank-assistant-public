"""The agent loop, written by hand.

One question in, one result out. Each turn of the loop is one model call. The
model either asks for tools, or writes a draft answer. The loop stops when:

    - a draft passes the number check          -> answered
    - the model says it cannot answer          -> refused
    - a tool refuses on permission             -> refused, at once
    - a second draft fails the checks          -> refused
    - MAX_STEPS model calls have been made     -> refused
    - TIME_LIMIT_SECONDS have passed           -> refused
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

import httpx

from bankassist import config
from bankassist.citation_check import citations_in, misplaced_numbers, passage_numbers_in, tidy, uncited_sentences
from bankassist.compose import compose, placeholders_in
from bankassist.facts import FactBook
from bankassist.llm import LlmReply
from bankassist.number_check import iso_dates, typed_numbers, unverified_numbers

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


async def run_agent(
    question: str,
    llm: Llm,
    call_tool: ToolCaller,
    tool_specs: list[dict[str, Any]],
    system_prompt: str,
    max_steps: int = config.MAX_STEPS,
    time_limit_s: float = config.TIME_LIMIT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> AgentResult:
    started = clock()
    book = FactBook()
    result = AgentResult(status="refused", text=REFUSAL)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]
    redraft_used = False

    def refuse(reason: str, detail: str = "", show: bool = True) -> AgentResult:
        result.reason, result.detail = reason, detail
        result.text = f"{REFUSAL} ({detail})" if detail and show else REFUSAL
        result.seconds = clock() - started
        return result

    while result.steps < max_steps:
        remaining = time_limit_s - (clock() - started)
        if remaining <= 0:
            return refuse("time_limit", f"no answer within {time_limit_s:.0f} seconds")
        try:
            reply = await llm.chat(messages, tool_specs, timeout_s=remaining)
        except httpx.TimeoutException:
            return refuse("time_limit", f"no answer within {time_limit_s:.0f} seconds")
        result.steps += 1
        result.prompt_tokens += reply.prompt_tokens
        result.completion_tokens += reply.completion_tokens
        messages.append(reply.message)

        if reply.tool_calls:
            for call in reply.tool_calls:
                if call.arguments is None:
                    outcome = {"ok": False, "error": "invalid_input", "message": "arguments were not valid JSON"}
                else:
                    outcome = await call_tool(call.name, call.arguments)
                result.tool_calls.append({"name": call.name, "arguments": call.arguments, "ok": bool(outcome.get("ok"))})
                if outcome.get("error") == "permission_denied":
                    return refuse("permission_denied", outcome["message"])
                # What the model sees is the tool result as data, in a tool message.
                messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(book.add(call.name, outcome))})
            continue

        draft = iso_dates(tidy(reply.content.strip()))
        if draft.startswith(DECLINE_MARK):
            reason = draft[len(DECLINE_MARK):].lstrip(": ").strip()
            # The model's reason is shown only if it contains no number of its own.
            return refuse("model_declined", reason, show=not typed_numbers(reason, book.results))
        if not book.any_data:
            return refuse("no_verified_data", "no tool returned data for this question")

        problem = _check(draft, book)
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
            result.seconds = clock() - started
            return result
        if redraft_used:
            # The detail quotes the blocked numbers, so it goes to the log and not to the user.
            return refuse("blocked_by_check", problem, show=False)
        redraft_used = True
        messages.append({"role": "user", "content": (
            f"Your draft was not accepted: {problem}. Rewrite it. Use the ids in curly braces "
            "for every figure and for every number from a passage, end every sentence taken from a "
            "passage with that passage's id in square brackets, and type no digits yourself."
        )})

    return refuse("step_limit", f"no answer within {max_steps} model calls")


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
