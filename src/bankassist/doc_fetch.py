"""Fetch each document once and keep the file, so a reload needs no network."""

from __future__ import annotations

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


def fetch_all(docs: list[dict], folder: Path = config.DOCUMENTS_DIR) -> int:
    """Download every document that is not already on disk. Returns how many requests were sent."""
    folder.mkdir(parents=True, exist_ok=True)
    sent = 0
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=120) as http:
        for doc in docs:
            path = local_file(doc, folder)
            if path.exists():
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
            path.write_bytes(response.content)
    return sent
