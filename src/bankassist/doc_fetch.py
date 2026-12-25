"""Fetch each document once and keep the file, so a reload needs no network.

fetched.json beside the files says which address and edition each one is. When an
entry in documents.yaml is pointed at another address or gets another date, its
file is fetched again: the old text must not be stored under the new date."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import httpx

from bankassist import config

USER_AGENT = "bank-assistant-study/0.1 (document loader)"


def local_file(doc: dict, folder: Path = config.DOCUMENTS_DIR) -> Path:
    """Where this document's file is kept. A planted test document is already a file in the repo."""
    if doc.get("file"):
        return config.PROJECT_ROOT / doc["file"]
    return folder / f"{doc['id']}.{doc['format']}"  # the address does not always end in .pdf


def _edition(doc: dict) -> dict:
    return {"url": doc["url"], "published": str(doc.get("published"))}


def not_as_listed(docs: list[dict], folder: Path = config.DOCUMENTS_DIR) -> list[str]:
    """The documents whose file is not the one the list was written from (its `sha256`). Several addresses name no
    edition, so a publisher can replace the file; the date printed under a quotation would then be the old one's."""
    return [doc["id"] for doc in docs if doc.get("sha256") and local_file(doc, folder).exists()
            and hashlib.sha256(local_file(doc, folder).read_bytes()).hexdigest() != doc["sha256"]]


def fetch_all(docs: list[dict], folder: Path = config.DOCUMENTS_DIR) -> int:
    """Download every document that is not already on disk in the listed edition.
    Returns how many requests were sent."""
    folder.mkdir(parents=True, exist_ok=True)
    ledger = folder / "fetched.json"
    fetched = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else {}
    sent = 0

    def note(doc: dict) -> None:
        if fetched.get(doc["id"]) != _edition(doc):
            fetched[doc["id"]] = _edition(doc)
            ledger.write_text(json.dumps(fetched, indent=1, sort_keys=True), encoding="utf-8")

    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=120) as http:
        for doc in docs:
            path = local_file(doc, folder)
            if doc.get("file"):
                continue  # a planted document is part of the repo
            # a file from before fetched.json existed is taken to be the listed edition
            if path.exists() and fetched.get(doc["id"], _edition(doc)) == _edition(doc):
                note(doc)
                continue
            if sent:
                time.sleep(config.MIN_SECONDS_BETWEEN_REQUESTS)
            for attempt in range(config.MAX_TRIES):
                response = http.get(doc["url"])
                sent += 1
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
                time.sleep(2 ** (attempt + 1))
            response.raise_for_status()
            if doc["format"] == "pdf" and not response.content.lstrip()[:5] == b"%PDF-":
                raise ValueError(f"{doc['id']}: {doc['url']} did not answer with a PDF (a notice or an error page?); nothing was stored")
            part = path.with_name(path.name + ".part")
            part.write_bytes(response.content)
            part.replace(path)  # a crash mid-write never leaves half a document that later runs take for a whole one
            note(doc)
    return sent
