"""Measure retrieval on a file of questions, without the language model.

    python -m bankassist.retrieval_report tests/dev_retrieval.yaml

For each question it prints the best re-ranker score and whether the expected
passage came back. The summary shows, for a range of thresholds, how many
answerable questions got their passage (recall) and how many unanswerable
questions got any passage at all (false accepts).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import psycopg
import yaml

from bankassist import config
from bankassist.embed import Embedder
from bankassist.rerank import Reranker
from bankassist.retrieval import Found, Retriever

THRESHOLDS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0)


def measure(retriever: Retriever, questions: list[dict[str, Any]], collections: list[str]) -> list[dict[str, Any]]:
    """Per question: every scored candidate, and which of them contain an expected phrase."""
    rows = []
    for item in questions:
        found: list[Found] = retriever.scored(item["q"], collections)
        texts = dict(retriever.conn.execute(
            "SELECT chunk_id, text FROM chunks WHERE chunk_id = ANY(%s)", ([f.chunk_id for f in found],)).fetchall())
        expect = item.get("expect")
        right = [f for f in found if expect and any(phrase.lower() in texts[f.chunk_id].lower() for phrase in expect)]
        rows.append({"q": item["q"], "answerable": bool(expect), "found": found, "right": right})
    return rows


def hit(row: dict[str, Any], threshold: float, limit: int = config.PASSAGES_RETURNED) -> bool:
    """Would search() have returned an expected passage at this threshold?"""
    returned = [f for f in row["found"] if f.score >= threshold][:limit]
    return any(f in row["right"] for f in returned)


def summary(rows: list[dict[str, Any]], threshold: float) -> tuple[int, int, int, int]:
    """(answerable questions that got their passage, answerable, unanswerable that got any passage, unanswerable)."""
    answerable = [row for row in rows if row["answerable"]]
    others = [row for row in rows if not row["answerable"]]
    accepted = sum(1 for row in others if row["found"] and row["found"][0].score >= threshold)
    return sum(hit(row, threshold) for row in answerable), len(answerable), accepted, len(others)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    items = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))["questions"]
    with psycopg.connect(config.READER_DSN, autocommit=True) as conn:
        results = measure(Retriever(conn, Embedder(), Reranker()), items, ["public_guidance"])
        state = conn.execute("SELECT index_version, chunker, chunks FROM index_state").fetchone()
    print(f"index {state[0]} ({state[1]}, {state[2]} passages), re-ranker {config.RERANK_MODEL}")
    for row in results:
        best = row["found"][0].score if row["found"] else float("nan")
        right = max((f.score for f in row["right"]), default=None)
        in_pool = "-" if not row["answerable"] else ("not in pool" if right is None else f"right passage {right:6.2f}")
        print(f"  top {best:6.2f}  {in_pool:22s} {row['q']}")
    for threshold in THRESHOLDS:
        got, of, accepted, others = summary(results, threshold)
        mark = "  <- configured" if threshold == config.RELEVANCE_THRESHOLD else ""
        print(f"threshold {threshold:4.1f}: recall {got}/{of}, false accepts {accepted}/{others}{mark}")
