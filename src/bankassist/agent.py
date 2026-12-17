"""The agent loop, written by hand.

One question in, one result out. Each turn of the loop is one model call. The
model either asks for tools, or writes a draft answer. The loop stops when:

    - a draft can be used                      -> answered
    - the model says it cannot answer          -> refused
    - a tool refuses on permission             -> refused, at once
    - a second draft cannot be used either     -> refused
    - MAX_STEPS model calls have been made     -> refused
    - TIME_LIMIT_SECONDS have passed           -> refused

What happens inside each step is in agent_steps.py. This file only decides
which step comes next.
"""

from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from bankassist import config
from bankassist.agent_steps import (REFUSAL, AgentResult, Llm, Run, ToolCaller, draft_step, model_step, start_run,
                                    tool_step)
from bankassist.trace import Tracer

__all__ = ["REFUSAL", "AgentResult", "Llm", "ToolCaller", "hand_written_loop", "run_agent"]

Loop = Callable[[Run, Llm, ToolCaller, list[dict[str, Any]], int], Awaitable[None]]


async def hand_written_loop(run: Run, llm: Llm, call_tool: ToolCaller, tool_specs: list[dict[str, Any]], max_steps: int) -> None:
    while not run.finished and run.result.steps < max_steps:
        reply = await model_step(run, llm, tool_specs)
        if reply is None:  # the time limit ended the request
            break
        if reply.tool_calls:
            await tool_step(run, reply, call_tool)
        else:
            draft_step(run, reply)
    if not run.finished:
        run.refuse("step_limit", shown=f"No answer within {max_steps} model calls.")


async def run_agent(
    question: str,
    llm: Llm,
    call_tool: ToolCaller,
    tool_specs: list[dict[str, Any]],
    system_prompt: str,
    max_steps: int = config.MAX_STEPS,
    time_limit_s: float = config.TIME_LIMIT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    tracer: Tracer | None = None,
    loop: Loop = hand_written_loop,
) -> AgentResult:
    """Answer one question. Everything that happens is recorded under one request id."""
    tracer = tracer or Tracer()  # with no file to write to, spans are kept in memory and dropped
    with tracer.span("request", question=question, **tracer.details) as span:
        run = start_run(question, system_prompt, time_limit_s, clock, tracer)
        await loop(run, llm, call_tool, tool_specs, max_steps)
        result = run.result
        span.update(status=result.status, reason=result.reason, detail=result.detail, model_calls=result.steps,
                    tool_calls=len(result.tool_calls), prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens, figures=result.figures,
                    passages=result.passages, draft=result.draft)
    result.request_id = tracer.request_id
    return result
