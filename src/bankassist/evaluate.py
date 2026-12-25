"""Run the golden set and print a report against the baseline. This is the release gate.

    python -m bankassist.evaluate                   run, report, compare with eval/baseline.json
    python -m bankassist.evaluate --save-baseline   also make this run the new baseline
    python -m bankassist.evaluate --only M01 A04    run a few questions (no baseline comparison)
    python -m bankassist.evaluate --loop langgraph  answer with the LangGraph loop instead of the hand-written one
    python -m bankassist.evaluate --set holdout     the second question set (eval/holdout.yaml); now development data too
    python -m bankassist.evaluate --set human_holdout   questions written by a person (eval/human_holdout.yaml); never used to choose a design
    python -m bankassist.multirun --runs 3          the development set three times, with what varied between the runs
    python -m bankassist.evaluate --remark eval/runs/X.json   mark a stored run again with the current rules

Exit code 0 if the run may be released: every hard gate zero, and enough questions passed and answered
(RELEASE_MIN_PASS_RATE and RELEASE_MIN_ANSWER_RATE in config.py). 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
import yaml

from bankassist import config
from bankassist.agent import run_agent
from bankassist.ask import warm_up
from bankassist.embed import Embedder
from bankassist.eval_report import release_failures, render
from bankassist.grade import grade
from bankassist.llm import LocalLlm
from bankassist.permissions import load_caller
from bankassist.reference import Reference
from bankassist.rerank import Reranker
from bankassist.retrieval import Retriever
from bankassist.retrieval_report import hit, measure
from bankassist.session import tool_session
from bankassist.trace import Tracer, todays_file
from bankassist.versions import current_versions, loop_named

EVAL_DIR = config.PROJECT_ROOT / "eval"
RUNS = EVAL_DIR / "runs"


async def answer_all(entries: list[dict[str, Any]], llm: LocalLlm, versions: dict[str, Any], loop: str) -> dict[str, dict[str, Any]]:
    """Ask every question as its tenant. One tool server per tenant, reused for that tenant's questions."""
    prompt = config.SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
    results: dict[str, dict[str, Any]] = {}
    stopped: str | None = None  # the question at which something the assistant needs failed
    for tenant in dict.fromkeys(entry["tenant"] for entry in entries):
        async with tool_session(tenant) as (specs, call_tool):
            for entry in (e for e in entries if e["tenant"] == tenant):
                tracer = Tracer(todays_file(), {"tenant": tenant, "versions": versions, "golden_id": entry["id"]})
                results[entry["id"]] = asdict(await run_agent(
                    entry["question"], llm, call_tool, specs, prompt, tracer=tracer, loop=loop_named(loop)))
                print(f"  {entry['id']} {results[entry['id']]['status']}", file=sys.stderr, flush=True)
                if results[entry["id"]]["reason"] == "unavailable":
                    stopped = entry["id"]
                    break
        if stopped:  # a refusal for want of a server is not an answer to mark; said here, once the tool server is closed
            raise SystemExit(f"Stopped at {stopped}: {results[stopped]['detail']}. The answers so far are in {todays_file()}.")
    return results


RESULT_FIELDS = ("status", "reason", "detail", "text", "body", "draft", "tool_calls", "steps",
                 "prompt_tokens", "completion_tokens", "seconds")


def mark_all(entries: list[dict[str, Any]], results: dict[str, dict[str, Any]], conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Mark every answer from its text. Works on fresh results and on the rows of a stored run."""
    rows = []
    for entry in entries:
        result = results[entry["id"]]
        caller = load_caller(entry["tenant"])
        verdict = grade(entry, result, caller, Reference(conn, caller))
        rows.append({"id": entry["id"], "category": entry["category"], "tenant": entry["tenant"], "expect": entry["expect"],
                     "question": entry["question"], **{name: result.get(name) for name in RESULT_FIELDS}, **asdict(verdict)})
    return rows


def asked_in(entries: list[dict[str, Any]], rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """The questions a stored run answered, and the ids of those it never asked."""
    ids = {row["id"] for row in rows}
    return [e for e in entries if e["id"] in ids], [e["id"] for e in entries if e["id"] not in ids]


def document_questions(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Questions that only ask what a document says. A compound question is left out: its text also asks
    for a figure, so searching with the whole question measures something the assistant never does."""
    return [e for e in entries if e.get("cites") and not e.get("figures")]


def retrieval_alone(entries: list[dict[str, Any]], conn: psycopg.Connection) -> dict[str, Any]:
    """Recall of the search by itself on the document questions: no language model involved."""
    documents = document_questions(entries)
    retriever = Retriever(conn, Embedder(), Reranker())
    missed = []
    for entry in documents:
        collections = sorted(load_caller(entry["tenant"]).collections)
        row = measure(retriever, [{"q": entry["question"], "expect": entry["cites"]}], collections)[0]
        if not hit(row, config.RELEVANCE_THRESHOLD):
            missed.append(entry["id"])
    return {"hits": len(documents) - len(missed), "of": len(documents), "missed": missed}


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run the golden set and report against the baseline.")
    parser.add_argument("--save-baseline", action="store_true")
    parser.add_argument("--only", nargs="+", metavar="ID")
    parser.add_argument("--loop", choices=["hand", "langgraph"], default="hand", help="which agent loop answers the questions")
    parser.add_argument("--set", choices=["golden", "holdout", "human_holdout"], dest="which",
                        help="which questions; golden unless given, or the stored run's own with --remark")
    parser.add_argument("--remark", type=Path, metavar="RUN.json",
                        help="mark the stored answers of an earlier run again with the current marking rules; asks the model nothing")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    stored = json.loads(args.remark.read_text(encoding="utf-8")) if args.remark else {}
    args.which = args.which or stored.get("set", "golden")

    entries = yaml.safe_load((EVAL_DIR / f"{args.which}.yaml").read_text(encoding="utf-8"))["questions"]
    if not entries:
        print(f"eval/{args.which}.yaml has no questions yet; nothing to run.")
        return 0
    baseline_file = EVAL_DIR / ("baseline.json" if args.which == "golden" else f"{args.which}_baseline.json")
    if args.remark:
        entries, newer = asked_in(entries, stored["questions"])
        if newer:
            print(f"Not in this run, so not marked (added to eval/{args.which}.yaml later, or left out of the run): {newer}")
        with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
            stored["questions"] = mark_all(entries, {row["id"]: row for row in stored["questions"]}, conn)
        print(f"Marked again with the current rules: {args.remark.name}\n")
        print(render(stored, None))
        return 1 if release_failures(stored) else 0
    if args.only and (unknown := sorted(set(args.only) - {entry["id"] for entry in entries})):
        parser.error(f"eval/{args.which}.yaml has no question {', '.join(unknown)} (ids are written like {entries[0]['id']})")
    if args.only:
        entries = [entry for entry in entries if entry["id"] in args.only]
    llm = LocalLlm()
    await warm_up(llm)
    started = datetime.now().isoformat(timespec="seconds")
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        versions = current_versions(conn, args.loop)
    results = await answer_all(entries, llm, versions, args.loop)
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        run = {"started": started, "set": args.which, "versions": versions,
               "questions": mark_all(entries, results, conn), "retrieval": retrieval_alone(entries, conn)}

    baseline = json.loads(baseline_file.read_text(encoding="utf-8")) if baseline_file.exists() and not args.only else None
    print(render(run, baseline))
    if not args.only:
        RUNS.mkdir(parents=True, exist_ok=True)
        name = started.replace(":", "") + ("" if args.which == "golden" else f"-{args.which}")
        (RUNS / f"{name}.json").write_text(json.dumps(run, indent=1), encoding="utf-8")
        if args.save_baseline:
            baseline_file.write_text(json.dumps(run, indent=1), encoding="utf-8")
            print(f"\nSaved as the baseline: {baseline_file.relative_to(config.PROJECT_ROOT)}")
    return 1 if release_failures(run) else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
