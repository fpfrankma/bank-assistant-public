"""What the evaluator checks an answer against: the database, read without the assistant's tools.

Every method answers one question about something an answer printed:

    value       what should this figure be?            (independent.py, from the FDIC's columns)
    names       what is this certificate's bank called?
    banks_in    how many banks in this state may the caller see?
    passage     is this quoted text a stored passage, and in which documents?
    definition  what line should define this metric?   (from metrics.yaml, rendered here again)
    sources     what source lines should a figure or a quotation carry?
    returned    which figure did each id name?         (the run's own tool calls, replayed)

The last one uses the assistant's tools, so it is not an independent check of
a value: that is `value`. It checks that each id printed in an answer points
at the figure the tools returned under that id, so a reader can trace it.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg

import hashlib

import yaml

from bankassist import config
from bankassist.facts import FactBook
from bankassist.independent import AMOUNTS, banks_in_state, figure
from bankassist.metrics import load_metrics
from bankassist.permissions import Caller
from bankassist.tools import Toolbox

METRICS_FILE = config.PROJECT_ROOT / "metrics.yaml"


class Reference:
    def __init__(self, conn: psycopg.Connection, caller: Caller) -> None:
        self.conn, self.caller = conn, caller

    def value(self, read: dict[str, Any]) -> str | None:
        """The value a stated figure should have, in the form the answer reader returns it.
        `read` has metric, kind, certs or state, and quarters."""
        certs = read["certs"] or banks_in_state(self.conn, read["state"], self.caller.banks)
        values = [figure(self.conn, read["metric"], list(certs), quarter) for quarter in read["quarters"]]
        if read["kind"] == "value":
            return None if values[0] is None else str(values[0])
        first, last = values
        if first is None or last is None:
            return None
        if read["kind"] == "change":
            return f"{last - first:+}"
        if read["metric"] not in AMOUNTS or first == 0:
            return None
        percent, places = (last - first) / first * 100, Decimal("0.01")
        while percent != 0 and percent.quantize(places, rounding=ROUND_HALF_UP) == 0:  # never round a change to zero
            places = places / 10
        return f"{percent.quantize(places, rounding=ROUND_HALF_UP):+}"

    def names(self, cert: int) -> set[str]:
        """The ways an answer may name this bank: "Name" or "Name, City, ST"."""
        row = self.conn.execute("SELECT name, city, stalp FROM institutions WHERE cert = %s", (cert,)).fetchone()
        return {row[0], f"{row[0]}, {row[1]}, {row[2]}"} if row else set()

    def banks_in(self, state: str) -> int:
        return len(banks_in_state(self.conn, state, self.caller.banks))

    def passage(self, text: str) -> list[dict[str, Any]]:
        """Every stored passage with exactly this text, its own quotation marks printed as single ones. The same text
        can be stored in more than one document."""
        rows = self.conn.execute(
            "SELECT d.collection, d.superseded, d.title, d.agency, d.published, c.page_start, c.page_end, d.url"
            " FROM chunks c JOIN documents d USING (doc_id) WHERE translate(c.text, %s, %s) = %s",
            ('"\u201c\u201d', "'\u2018\u2019", text)).fetchall()
        return [{"collection": collection, "superseded": superseded, "title": title, "url": url,
                 # The line an answer must print for this passage after its id: written here again, not taken from compose.py.
                 "heading": " | ".join([title, agency, published, f"page {first}" if first == last else f"pages {first} to {last}",
                                        url or "local file, no public address"])}
                for collection, superseded, title, agency, published, first, last, url in rows]

    def definition(self, metric: str) -> str:
        entry = yaml.safe_load(METRICS_FILE.read_text(encoding="utf-8"))["metrics"][metric]
        parts = entry["formula"]
        formula = (f"{parts['multiply_by']} * sum({parts['numerator']}) / sum({parts['denominator']})"
                   if parts.get("denominator") else f"sum({parts['numerator']})")
        return f"{entry['label']}: {entry['definition']} Formula: {formula}. Grain: {entry['grain']}."

    def sources(self) -> dict[str, str]:
        """The source line a figure must carry, and the one a quotation must carry."""
        data = self.conn.execute("SELECT index_name FROM load_state WHERE endpoint = 'financials'").fetchone()[0]
        index = self.conn.execute("SELECT index_version FROM index_state").fetchone()[0]
        metrics = hashlib.sha256(METRICS_FILE.read_bytes()).hexdigest()[:12]
        return {"figure": f"FDIC BankFind Suite API, financials endpoint, data version {data}; metric definitions version {metrics}",
                "quote": f"Document passage index version {index}"}

    def returned(self, tool_calls: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """F1, F2, ... as the run's get_metric calls returned them, replayed in the same order."""
        tools, book = Toolbox(self.caller, self.conn, load_metrics()), FactBook()
        for call in tool_calls:
            if call["name"] == "get_metric" and call["ok"] and call["arguments"] is not None:
                book.add("get_metric", tools.call("get_metric", call["arguments"]))
        return {fid: {"metric": f.metric, "kind": f.kind, "certs": sorted(f.certs), "state": f.state,
                      "quarters": list(f.quarters), "value": f.value, "note": f.note} for fid, f in book.facts.items()}
