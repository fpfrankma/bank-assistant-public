"""Run the golden set and print a report against the baseline. This is the release gate.

    python -m bankassist.evaluate                   run, report, compare with eval/baseline.json
    python -m bankassist.evaluate --save-baseline   also make this run the new baseline
    python -m bankassist.evaluate --only M01 A04    run a few questions (no baseline comparison)
    python -m bankassist.evaluate --loop langgraph  answer with the LangGraph loop instead of the hand-written one

Exit code 0 if every hard gate is zero, 1 otherwise.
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
from bankassist.eval_report import gate_counts, render
from bankassist.grade import grade
from bankassist.llm import LocalLlm
from bankassist.permissions import load_caller
from bankassist.rerank import Reranker
from bankassist.retrieval import Retriever
from bankassist.retrieval_report import hit, measure
from bankassist.session import tool_session
from bankassist.trace import Tracer, todays_file
from bankassist.versions import current_versions, loop_named

EVAL_DIR = config.PROJECT_ROOT / "eval"
GOLDEN, BASELINE, RUNS = EVAL_DIR / "golden.yaml", EVAL_DIR / "baseline.json", EVAL_DIR / "runs"


async def answer_all(entries: list[dict[str, Any]], llm: LocalLlm, versions: dict[str, Any], loop: str) -> dict[str, dict[str, Any]]:
    """Ask every question as its tenant. One tool server per tenant, reused for that tenant's questions."""
    prompt = config.SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
    results: dict[str, dict[str, Any]] = {}
    for tenant in dict.fromkeys(entry["tenant"] for entry in entries):
        async with tool_session(tenant) as (specs, call_tool):
            for entry in (e for e in entries if e["tenant"] == tenant):
                tracer = Tracer(todays_file(), {"tenant": tenant, "versions": versions, "golden_id": entry["id"]})
                results[entry["id"]] = asdict(await run_agent(
                    entry["question"], llm, call_tool, specs, prompt, tracer=tracer, loop=loop_named(loop)))
                print(f"  {entry['id']} {results[entry['id']]['status']}", file=sys.stderr, flush=True)
    return results


def mark_all(entries: list[dict[str, Any]], results: dict[str, dict[str, Any]], conn: psycopg.Connection) -> list[dict[str, Any]]:
    rows = []
    for entry in entries:
        result = results[entry["id"]]
        stored = {chunk_id: {"text": text, "collection": collection} for chunk_id, text, collection in conn.execute(
            "SELECT c.chunk_id, c.text, d.collection FROM chunks c JOIN documents d USING (doc_id) WHERE c.chunk_id = ANY(%s)",
            (result["passages_cited"],)).fetchall()}
        verdict = grade(entry, result, load_caller(entry["tenant"]), stored)
        rows.append({"id": entry["id"], "category": entry["category"], "tenant": entry["tenant"],
                     "question": entry["question"], **result, **asdict(verdict)})
    return rows


def retrieval_alone(entries: list[dict[str, Any]], conn: psycopg.Connection) -> dict[str, Any]:
    """Recall of the search by itself on the document questions: no language model involved."""
    documents = [e for e in entries if e.get("cites")]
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
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    entries = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["questions"]
    if args.only:
        entries = [entry for entry in entries if entry["id"] in args.only]
    llm = LocalLlm()
    await warm_up(llm)
    started = datetime.now().isoformat(timespec="seconds")
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        versions = current_versions(conn, args.loop)
    results = await answer_all(entries, llm, versions, args.loop)
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        run = {"started": started, "versions": versions,
               "questions": mark_all(entries, results, conn), "retrieval": retrieval_alone(entries, conn)}

    baseline = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() and not args.only else None
    print(render(run, baseline))
    if not args.only:
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / f"{started.replace(':', '')}.json").write_text(json.dumps(run, indent=1), encoding="utf-8")
        if args.save_baseline:
            BASELINE.write_text(json.dumps(run, indent=1), encoding="utf-8")
            print(f"\nSaved as the baseline: {BASELINE.relative_to(config.PROJECT_ROOT)}")
    return 1 if any(gate_counts(run).values()) else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
