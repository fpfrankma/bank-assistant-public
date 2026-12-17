"""Tracing: what happened during one request, written as JSON lines.

Every request gets one id. Each step of the request (a model call, a tool
call, the checks on a draft) is a span: one JSON object on one line, with the
request id, when it started and ended, and what happened in it. The last line
for a request is the "request" span, which carries the outcome and the versions
of everything that produced it.

Traces are files under data/traces/, one per day. Nothing is sent anywhere.
"""

from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from bankassist import config

TRACE_DIR = config.PROJECT_ROOT / "data" / "traces"


class Tracer:
    """Collects the spans of one request and appends them to a file."""

    def __init__(self, path: Path | None = None, details: dict[str, Any] | None = None) -> None:
        self.request_id = uuid.uuid4().hex[:16]
        self.path = path
        self.details = details or {}  # recorded on the request span: who asked, and the versions in use
        self.spans: list[dict[str, Any]] = []

    @contextmanager
    def span(self, kind: str, **details: Any) -> Iterator[dict[str, Any]]:
        """Time a step. The caller adds what it learns to the yielded dict."""
        record: dict[str, Any] = {"request_id": self.request_id, "span": kind, "seq": len(self.spans) + 1,
                                  "start": datetime.now().isoformat(timespec="milliseconds"), **details}
        self.spans.append(record)
        began = time.monotonic()
        try:
            yield record
        finally:
            record["ms"] = round((time.monotonic() - began) * 1000, 1)
            record["end"] = datetime.now().isoformat(timespec="milliseconds")
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as out:
                    out.write(json.dumps(record) + "\n")


def todays_file() -> Path:
    return TRACE_DIR / f"{datetime.now():%Y-%m-%d}.jsonl"


def read(path: Path) -> dict[str, list[dict[str, Any]]]:
    """All spans in a trace file, grouped by request id, in the order they were written."""
    requests: dict[str, list[dict[str, Any]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        requests.setdefault(record["request_id"], []).append(record)
    return requests
