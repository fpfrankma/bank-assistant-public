"""Read a trace file and explain where the time went.

    python -m bankassist.trace_report                      summary of today's requests, then the slowest one
    python -m bankassist.trace_report --request <id>       one request, span by span
    python -m bankassist.trace_report --file <path>        another day's file
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

import httpx

from bankassist import config
from bankassist.local_only import NotLocal, require_local
from bankassist.trace import read, todays_file


def root(spans: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((span for span in spans if span["span"] == "request"), None)


def explain(spans: list[dict[str, Any]]) -> list[str]:
    """One request as a timeline: each step, how long it took, and what share of the request that is."""
    request = root(spans)
    total = request["ms"]
    # A request that ended in an exception has no outcome: its span was closed before one was known.
    lines = [f"Request {request['request_id']}  tenant {request.get('tenant')}  {request.get('status') or 'ended in an error'}"
             f"{': ' + request['reason'] if request.get('reason') else ''}  {total / 1000:.1f} s",
             f"  question: {request['question']}"]
    for span in sorted((s for s in spans if s["span"] != "request"), key=lambda s: s["seq"]):
        share = f"{100 * span['ms'] / total:3.0f}%"
        if span["span"] == "model_call":
            what = (f"model call {span['step']}: {span.get('prompt_tokens', 0)} tokens in, {span.get('completion_tokens', 0)} out, "
                    + ("ran into the time limit" if span.get("timed_out") else "came after the time limit" if span.get("late")
                       else f"failed: {span['error']}" if span.get("error")
                       else f"first token after {span.get('first_token_ms')} ms, asked for {span.get('asked_for')}"))
        elif span["span"] == "tool_call":
            inside = span.get("inside_tool_ms") or {}
            steps = ", ".join(f"{name} {ms:.0f} ms" for name, ms in inside.items() if name != "total")
            what = f"tool {span['tool']}: {'ok' if span.get('ok') else span.get('error')}" + (f" ({steps})" if steps else "")
            if span.get("passages"):
                what += f"; passages {[p[0] for p in span['passages']]}"
        else:
            what = f"checks: {span.get('problem') or 'passed'}"
        lines.append(f"  {span['ms'] / 1000:6.2f} s {share}  {what}")
    accounted = sum(span["ms"] for span in spans if span["span"] != "request")
    lines.append(f"  {(total - accounted) / 1000:6.2f} s {100 * (total - accounted) / total:3.0f}%  between steps")
    versions = request.get("versions") or {}
    lines.append("  versions: " + ", ".join(f"{name} {value}" for name, value in versions.items()))
    return lines


def serving_numbers(requests: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Latency, time to first token and generation speed, over every request in the file.

    The server sends a tool call as one piece when it is complete, so only a reply
    written as text (a draft) streams token by token. Time to first token and
    generation speed are therefore measured on drafts only."""
    roots = [r for r in (root(spans) for spans in requests.values()) if r]
    calls = [s for spans in requests.values() for s in spans if s["span"] == "model_call" and s.get("first_token_ms")]
    drafts = [call for call in calls if call.get("asked_for") == "draft"]
    tool_requests = [call for call in calls if call.get("asked_for") != "draft"]
    unfinished = sum(1 for spans in requests.values() for s in spans if s["span"] == "model_call" and (s.get("timed_out") or s.get("late")))
    seconds = sorted(r["ms"] / 1000 for r in roots)
    # Speed: tokens written, over the time after the first token, for drafts of at least 20 tokens.
    speeds = [call["completion_tokens"] / ((call["ms"] - call["first_token_ms"]) / 1000) for call in drafts
              if call["completion_tokens"] >= 20 and call["ms"] > call["first_token_ms"]]
    share = lambda kind: 100 * sum(s["ms"] for spans in requests.values() for s in spans if s["span"] == kind) / sum(r["ms"] for r in roots)
    lines = [
        f"{len(roots)} requests, {len(calls)} model calls" + (f", {unfinished} more over the time limit" if unfinished else ""),
        f"Time per request: median {median(seconds):.1f} s, 95th percentile {seconds[math.ceil(0.95 * len(seconds)) - 1]:.1f} s, longest {seconds[-1]:.1f} s",
    ]
    if drafts:
        first = [call["first_token_ms"] / 1000 for call in drafts]
        lines.append(f"Time to first token of a written reply ({len(drafts)} drafts): median {median(first):.2f} s, longest {max(first):.2f} s")
    waits = [_wait_for_answer(spans) for spans in requests.values()]
    waits = sorted(w for w in waits if w is not None)
    if waits:
        lines.append(f"From the question to the first token of the draft that was shown ({len(waits)} answers): "
                     f"median {median(waits):.1f} s, longest {waits[-1]:.1f} s")
    if tool_requests:
        whole = [call["ms"] / 1000 for call in tool_requests]
        lines.append(f"Time for the model to ask for a tool ({len(tool_requests)} calls): median {median(whole):.2f} s, longest {max(whole):.2f} s")
    lines.append(f"Generation speed ({len(speeds)} drafts of 20 tokens or more): median {median(speeds):.0f} tokens per second"
                 if speeds else "Generation speed: no draft of 20 tokens or more")
    lines.append(f"Where the time went: model calls {share('model_call'):.0f}%, tool calls {share('tool_call'):.0f}%, checks {share('checks'):.1f}%")
    return lines


def _wait_for_answer(spans: list[dict[str, Any]]) -> float | None:
    """Seconds from the start of an answered request to the first token of its last draft."""
    request = root(spans)
    drafts = [s for s in spans if s["span"] == "model_call" and s.get("asked_for") == "draft" and s.get("first_token_ms")]
    if not request or request.get("status") != "answered" or not drafts:
        return None
    last = max(drafts, key=lambda s: s["seq"])
    began = datetime.fromisoformat(last["start"]) - datetime.fromisoformat(request["start"])
    return began.total_seconds() + last["first_token_ms"] / 1000


def model_memory() -> list[str]:
    """Memory each loaded model holds, as Ollama reports it. Another server would need its own way to ask."""
    try:
        url = require_local(config.LLM_BASE_URL).removesuffix("/v1") + "/api/ps"
        models = httpx.get(url, timeout=10, trust_env=False).json()["models"]
    except (NotLocal, httpx.HTTPError, KeyError, ValueError):
        return ["Model memory: not available from this server"]
    return [f"Model memory: {m['name']} holds {m['size'] / 1e9:.1f} GB, of which {m['size_vram'] / 1e9:.1f} GB on the GPU" for m in models]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Explain where the time went, from a trace file.")
    parser.add_argument("--file", type=Path, default=todays_file())
    parser.add_argument("--request")
    args = parser.parse_args()
    if not args.file.exists():
        sys.exit(f"{args.file} does not exist: no question was traced that day")
    everything = {rid: spans for rid, spans in read(args.file).items() if root(spans)}
    if not everything:
        sys.exit(f"{args.file} has no finished question yet")
    if args.request and args.request not in everything:
        sys.exit(f"{args.file} has no finished question {args.request}")
    if args.request:
        print("\n".join(explain(everything[args.request])))
    else:
        print("\n".join(serving_numbers(everything) + model_memory()))
        slowest = max(everything.values(), key=lambda spans: root(spans)["ms"])
        print("\nThe slowest request:\n" + "\n".join(explain(slowest)))
