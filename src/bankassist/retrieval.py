"""Find the stored passages that best answer a query.

    1. keyword search (PostgreSQL full text, rare words weighted up) puts forward up to 20 passages
    2. vector search (pgvector, cosine distance) puts forward up to 20
    3. the two lists are merged by reciprocal rank fusion
    4. a cross-encoder re-scores the best 20 of the merged list
    5. passages scoring below the relevance threshold are dropped; at most 4 are returned

Only passages in the caller's collections, from documents that are not
superseded, can be put forward at all: both searches carry that condition.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

import psycopg

from bankassist import config

SCOPE = "d.collection = ANY(%(collections)s) AND NOT d.superseded"


class EmbedsText(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class ScoresPassages(Protocol):
    def scores(self, query: str, texts: list[str]) -> list[float]: ...


@dataclass(frozen=True)
class Found:
    chunk_id: str
    score: float  # from the re-ranker
    keyword_rank: int | None
    vector_rank: int | None


def fuse(rankings: list[list[str]], k: int = config.RRF_K) -> list[str]:
    """Reciprocal rank fusion. Each list gives an item 1 / (k + its rank); sums decide the order."""
    totals: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            totals[item] = totals.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(totals, key=lambda item: (-totals[item], item))


class Retriever:
    def __init__(self, conn: psycopg.Connection, embedder: EmbedsText, reranker: ScoresPassages,
                 threshold: float = config.RELEVANCE_THRESHOLD) -> None:
        self.conn, self.embedder, self.reranker, self.threshold = conn, embedder, reranker, threshold

    def keyword(self, query: str, collections: list[str]) -> list[str]:
        """Passages that share words with the query, rarest shared words first.

        PostgreSQL stems the query ("defined" -> "defin") and drops stop words.
        A passage's score is the sum, over the query words it contains, of
        ln(passages / passages containing the word): a rare word such as
        "efficiency" counts for much more than a common one such as "ratio".
        PostgreSQL's own ts_rank has no such weighting, so it only breaks ties."""
        stemmed = self.conn.execute("SELECT plainto_tsquery('english', %s)::text", (query,)).fetchone()[0]
        words = sorted(set(re.findall(r"'(?:[^']|'')+'", stemmed)))  # each still in its quotes
        if not words:
            return []
        rows = self.conn.execute(
            f"""WITH words AS (
                    SELECT w, ln((SELECT count(*) FROM chunks)::float
                                 / (1 + (SELECT count(*) FROM chunks WHERE tsv @@ to_tsquery('simple', w)))) AS weight
                    FROM unnest(%(words)s::text[]) AS w)
                SELECT c.chunk_id
                FROM chunks c JOIN documents d USING (doc_id), to_tsquery('simple', %(any)s) q
                WHERE {SCOPE} AND c.tsv @@ q
                ORDER BY (SELECT sum(weight) FROM words WHERE c.tsv @@ to_tsquery('simple', w)) DESC,
                         ts_rank_cd(c.tsv, q) DESC, c.chunk_id
                LIMIT %(n)s""",
            {"words": words, "any": " | ".join(words), "collections": collections, "n": config.CANDIDATES_PER_SEARCH},
        ).fetchall()
        return [row[0] for row in rows]

    def vector(self, query: str, collections: list[str]) -> list[str]:
        vector = "[" + ",".join(repr(x) for x in self.embedder.embed([query])[0]) + "]"
        rows = self.conn.execute(
            f"SELECT c.chunk_id FROM chunks c JOIN documents d USING (doc_id)"
            f" WHERE {SCOPE} ORDER BY c.embedding <=> %(v)s::vector, c.chunk_id LIMIT %(n)s",
            {"v": vector, "collections": collections, "n": config.CANDIDATES_PER_SEARCH},
        ).fetchall()
        return [row[0] for row in rows]

    def scored(self, query: str, collections: list[str]) -> list[Found]:
        """Every re-ranked candidate, best first, before the threshold is applied."""
        keyword, vector = self.keyword(query, collections), self.vector(query, collections)
        pool = fuse([keyword, vector])[: config.RERANK_POOL]
        texts = dict(self.conn.execute("SELECT chunk_id, text FROM chunks WHERE chunk_id = ANY(%s)", (pool,)).fetchall())
        scores = self.reranker.scores(query, [texts[chunk_id] for chunk_id in pool])
        rank = lambda ranking, item: ranking.index(item) + 1 if item in ranking else None
        found = [Found(c, s, rank(keyword, c), rank(vector, c)) for c, s in zip(pool, scores)]
        return sorted(found, key=lambda f: (-f.score, f.chunk_id))

    def search(self, query: str, collections: list[str], limit: int = config.PASSAGES_RETURNED) -> list[dict[str, Any]]:
        kept = [f for f in self.scored(query, collections) if f.score >= self.threshold][:limit]
        rows = self.conn.execute(
            "SELECT c.chunk_id, c.text, c.page_start, c.page_end, d.title, d.agency, d.url, d.published"
            " FROM chunks c JOIN documents d USING (doc_id) WHERE c.chunk_id = ANY(%s)",
            ([f.chunk_id for f in kept],),
        ).fetchall()
        by_id = {row[0]: row for row in rows}
        return [
            {
                "passage_id": f.chunk_id,
                "text": by_id[f.chunk_id][1],
                "pages": _pages(by_id[f.chunk_id][2], by_id[f.chunk_id][3]),
                "document": dict(zip(("title", "agency", "url", "published"), by_id[f.chunk_id][4:])),
                "score": round(f.score, 2),
            }
            for f in kept
        ]


def _pages(first: int, last: int) -> str:
    return f"page {first}" if first == last else f"pages {first} to {last}"
