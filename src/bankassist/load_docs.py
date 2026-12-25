"""Fetch the documents in documents.yaml, cut them into passages, embed and store them.

    python -m bankassist.load_docs

Like the bank-data loader, this replaces everything in one transaction, so the
stored index always matches documents.yaml and running it twice changes nothing.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import psycopg
import yaml

from bankassist import config
from bankassist.chunker import CHUNKER_VERSION, chunk_pages
from bankassist.doc_fetch import fetch_all, local_file, not_as_listed
from bankassist.doc_text import pages_of
from bankassist.embed import Embedder

REQUIRED = ("id", "collection", "title", "agency", "published", "superseded", "format")


def read_list(path=config.DOCUMENTS_FILE) -> list[dict]:
    docs = yaml.safe_load(path.read_text(encoding="utf-8"))["documents"]
    for doc in docs:
        missing = [key for key in REQUIRED if key not in doc]
        if missing or not (doc.get("url") or doc.get("file")):
            raise ValueError(f"document {doc.get('id')!r} is missing {missing or 'url or file'}")
    if len({doc["id"] for doc in docs}) != len(docs):
        raise ValueError("two documents share an id")
    return docs


def build(conn: psycopg.Connection, docs: list[dict], embedder: Embedder) -> dict:
    """Replace the stored documents and passages. Returns the new index_state row."""
    doc_rows, chunk_rows, fingerprint = [], [], hashlib.sha256()
    for doc in docs:
        path = local_file(doc)
        pages = pages_of(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        # Everything that is searched, shown or printed with a passage: a corrected title is another index.
        fingerprint.update(json.dumps([doc["id"], digest, doc["superseded"], doc["collection"], doc["title"], doc["agency"],
                                       doc.get("url"), str(doc["published"]), doc.get("superseded_by")]).encode())
        doc_rows.append((doc["id"], doc["collection"], doc["title"], doc["agency"], doc.get("url"),
                         str(doc["published"]), doc["superseded"], doc.get("superseded_by"), digest, len(pages)))
        for chunk in chunk_pages(pages):
            chunk_rows.append((f"{doc['id']}#{chunk.seq}", doc["id"], chunk.seq, chunk.page_start,
                               chunk.page_end, chunk.text, f"{doc['title']}. {chunk.text}"))
    # The title is embedded and indexed with each passage, so a passage that
    # never names its own schedule can still be found by it. Only `text` is quoted.
    vectors = embedder.embed([row[6] for row in chunk_rows])
    state = {
        "embedding_model": embedder.model, "embedding_digest": embedder.digest(), "chunker": CHUNKER_VERSION,
        "documents": len(doc_rows), "chunks": len(chunk_rows), "built_at": datetime.now(timezone.utc),
    }
    fingerprint.update(f"{state['embedding_model']}:{state['embedding_digest']}:{CHUNKER_VERSION}".encode())
    state["index_version"] = fingerprint.hexdigest()[:12]
    with conn.transaction():
        conn.execute("DELETE FROM chunks")
        conn.execute("DELETE FROM documents")
        conn.execute("DELETE FROM index_state")
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO documents VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", doc_rows)
            cur.executemany(
                "INSERT INTO chunks VALUES (%s,%s,%s,%s,%s,%s, to_tsvector('english', %s), %s::vector)",
                [(*row, "[" + ",".join(repr(x) for x in vector) + "]") for row, vector in zip(chunk_rows, vectors)],
            )
        conn.execute(
            "INSERT INTO index_state (index_version, embedding_model, embedding_digest, chunker, documents, chunks, built_at)"
            " VALUES (%(index_version)s, %(embedding_model)s, %(embedding_digest)s, %(chunker)s, %(documents)s, %(chunks)s, %(built_at)s)",
            state,
        )
    return state


if __name__ == "__main__":
    documents = read_list()
    requests = fetch_all(documents)
    changed = not_as_listed(documents)
    if changed:
        print(f"WARNING: not the files documents.yaml describes, so their printed dates may be wrong: {changed}. "
              "Look at each, then correct `published` and `sha256`.")
    with psycopg.connect(config.OWNER_DSN) as connection:
        result = build(connection, documents, Embedder())
    print(f"{requests} files fetched. Stored {result['documents']} documents as {result['chunks']} passages.")
    print(f"Index version {result['index_version']}: {result['embedding_model']} ({result['embedding_digest']}), {result['chunker']}.")
