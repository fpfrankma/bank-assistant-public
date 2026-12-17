"""What the evaluator checks an answer against: the database, read without the assistant's tools.

Every method answers one question about something an answer printed:

    value     what should this figure be?            (independent.py, from the FDIC's columns)
    names     what is this certificate's bank called?
    banks_in  how many banks in this state may the caller see?
    passage   is this quoted text a stored passage, and in which documents?
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg

from bankassist.independent import AMOUNTS, banks_in_state, figure
from bankassist.permissions import Caller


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
        return f"{((last - first) / first * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):+}"

    def names(self, cert: int) -> set[str]:
        """The ways an answer may name this bank: "Name" or "Name, City, ST"."""
        row = self.conn.execute("SELECT name, city, stalp FROM institutions WHERE cert = %s", (cert,)).fetchone()
        return {row[0], f"{row[0]}, {row[1]}, {row[2]}"} if row else set()

    def banks_in(self, state: str) -> int:
        return len(banks_in_state(self.conn, state, self.caller.banks))

    def passage(self, text: str) -> list[dict[str, Any]]:
        """Every stored passage with exactly this text. The same text can be stored in more than one document."""
        rows = self.conn.execute(
            "SELECT d.collection, d.superseded, d.title, d.url FROM chunks c JOIN documents d USING (doc_id) WHERE c.text = %s",
            (text,)).fetchall()
        return [{"collection": row[0], "superseded": row[1], "title": row[2], "url": row[3]} for row in rows]
