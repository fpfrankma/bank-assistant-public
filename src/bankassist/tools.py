"""The tools themselves. Every call goes through `Toolbox.call`, which always
does the same three things in the same order:

    1. check the arguments against the tool's schema
    2. check the caller may see every bank, or read the document collections, involved
    3. read the data, through a read-only database connection

The caller is fixed when the Toolbox is built. No argument can change it.
A refusal is a normal result ({"ok": false, ...}), not an exception, so the
model sees a plain reason it can pass on.
"""

from __future__ import annotations

import time
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import jsonschema
import psycopg

from bankassist import config
from bankassist.fetch import quarter_ends
from bankassist.metric_query import InvalidRequest, MetricRequest, run
from bankassist.metrics import MetricSet
from bankassist.permissions import Caller, PermissionDenied, require_banks
from bankassist.retrieval import Retriever
from bankassist.tool_schemas import tool_schemas

SOURCE_NAME = "FDIC BankFind Suite API, financials endpoint"


class Toolbox:
    def __init__(self, caller: Caller, conn: psycopg.Connection, metric_set: MetricSet,
                 retriever: Retriever | None = None) -> None:
        self.caller = caller
        self.conn = conn  # opened by the application with the read-only role
        self.metric_set = metric_set
        self.retriever = retriever
        self._handlers = {
            "find_bank": self._find_bank,
            "list_metrics": self._list_metrics,
            "get_metric": self._get_metric,
        }
        if retriever is not None:  # without a passage index there is no document tool to offer
            self._handlers["search_guidance"] = self._search_guidance
        schemas = tool_schemas(list(metric_set.metrics))
        self.schemas = {name: schemas[name] for name in self._handlers}

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self._handlers:
            return _refusal("unknown_tool", f"there is no tool named {name!r}")
        try:
            jsonschema.validate(arguments, self.schemas[name]["input_schema"])
        except jsonschema.ValidationError as problem:
            return _refusal("invalid_input", problem.message)
        if any(isinstance(value, str) and "\x00" in value for value in arguments.values()):
            return _refusal("invalid_input", "text may not contain a NUL character")
        began = time.monotonic()
        self._check_loaded(name)
        try:
            # Every query of one tool call reads the same snapshot, so a reload that commits halfway
            # through cannot mix two data versions in one result.
            with self.conn.transaction():
                if self.conn.autocommit:  # outside a test's own transaction, where it cannot be set
                    self.conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result = {"ok": True, **self._handlers[name](arguments)}
            # For the trace only. The agent loop removes it before the model or any check sees the result.
            result["timing_ms"] = {"total": round((time.monotonic() - began) * 1000, 1)}
            if name == "search_guidance":
                result["timing_ms"].update(getattr(self.retriever, "last_timing_ms", {}))
            return result
        except PermissionDenied as problem:
            return _refusal("permission_denied", str(problem))
        except (InvalidRequest, ValueError, OverflowError) as problem:  # an impossible date, or one before the year 1
            return _refusal("invalid_input", str(problem))

    def _check_loaded(self, name: str) -> None:
        """An empty database is a fault to report, not a wrong question or a bank the caller may not see. Not caught in
        call(): the tool server then answers with an error, and the user is told the service is not available."""
        missing = ("SELECT NOT EXISTS (SELECT 1 FROM index_state)", "load_docs") if name == "search_guidance" else (
            "SELECT NOT EXISTS (SELECT 1 FROM load_state WHERE endpoint = 'financials')", "load")
        if self.conn.execute(missing[0]).fetchone()[0]:
            raise RuntimeError(f"nothing is loaded: run python -m bankassist.{missing[1]}")

    # --- the tools ----------------------------------------------------------

    def _find_bank(self, args: dict[str, Any]) -> dict[str, Any]:
        # The caller's list is part of the query, so a bank outside it cannot match.
        pattern = "%" + args["name"].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self.conn.execute(
            "SELECT cert, name, city, stalp FROM institutions"
            " WHERE cert = ANY(%s) AND name ILIKE %s AND (%s::text IS NULL OR stalp = %s)"
            " ORDER BY asset DESC LIMIT 10",
            (sorted(self.caller.banks), pattern, args.get("state"), args.get("state")),
        ).fetchall()
        return {"matches": [_bank(row) for row in rows]}

    def _list_metrics(self, args: dict[str, Any]) -> dict[str, Any]:
        earliest, latest = self.conn.execute("SELECT min(repdte), max(repdte) FROM financials").fetchone()
        return {
            "metrics": [_describe(metric) for metric in self.metric_set.metrics.values()],
            "quarter_ends": {"earliest": earliest.isoformat(), "latest": latest.isoformat()},
            "metrics_version": self.metric_set.version,
        }

    def _get_metric(self, args: dict[str, Any]) -> dict[str, Any]:
        if "certs" in args:
            certs = args["certs"]
            require_banks(self.caller, certs)
            scope = "one bank" if len(certs) == 1 else f"{len(certs)} banks combined"
        else:
            certs = self._callers_banks_in(args["state"])
            if not certs:
                raise PermissionDenied(f"this caller may not see any banks in {args['state']}")
            scope = f"the {len(certs)} banks in {args['state']} this caller may see, combined"

        earliest, latest = self.conn.execute("SELECT min(repdte), max(repdte) FROM financials").fetchone()
        end = date.fromisoformat(args["end_quarter"]) if "end_quarter" in args else latest
        count = args.get("quarters", 1)
        if "start_quarter" in args:
            start = date.fromisoformat(args["start_quarter"])
            count = ((end.year - start.year) * 12 + end.month - start.month) // 3 + 1
            if not 1 <= count <= config.QUARTERS:
                raise InvalidRequest(f"start_quarter must be on or before end_quarter, and at most {config.QUARTERS} quarter ends apart")
        quarters = tuple(quarter_ends(end, count))
        if min(quarters) < earliest or max(quarters) > latest:
            raise InvalidRequest(f"data is loaded only for quarter ends from {earliest} to {latest}")
        values = run(self.conn, self.metric_set, MetricRequest(args["metric"], quarters, certs=tuple(certs)))

        banks = self.conn.execute(
            "SELECT cert, name, city, stalp FROM institutions WHERE cert = ANY(%s) ORDER BY name", (certs,)
        ).fetchall()
        if len(banks) != len(certs):  # else the answer would name fewer banks than its figure claims to cover
            raise InvalidRequest(f"no loaded bank has certificate number {sorted(set(certs) - {b[0] for b in banks})}")
        data_version = self.conn.execute(
            "SELECT index_name FROM load_state WHERE endpoint = 'financials'"
        ).fetchone()[0]
        return {
            "metric": _describe(self.metric_set.metrics[args["metric"]]),
            "scope": scope,
            "state": args.get("state"),
            "banks": [_bank(row) for row in banks] if "certs" in args else [],
            "values": [
                {
                    "quarter_end": v.quarter.isoformat(),
                    "value": None if v.value is None else str(v.value),
                    "numerator_total": None if v.numerator is None else str(v.numerator),
                    "denominator_total": None if v.denominator is None else str(v.denominator),
                    "banks_counted": v.banks,
                    "note": v.note,
                }
                for v in values
            ],
            "change": _change(values, self.metric_set.metrics[args["metric"]].unit),
            "source": {"name": SOURCE_NAME, "data_version": data_version},
            "loaded_quarter_ends": {"first": earliest.isoformat(), "last": latest.isoformat()},
            "metrics_version": self.metric_set.version,
        }

    def _search_guidance(self, args: dict[str, Any]) -> dict[str, Any]:
        if not self.caller.collections:
            raise PermissionDenied("this caller may not read any document collection")
        # The caller's collections go into the search itself, so a passage outside them cannot come back.
        passages = self.retriever.search(args["query"], sorted(self.caller.collections))
        result: dict[str, Any] = {
            "passages": passages,
            "index_version": self.conn.execute("SELECT index_version FROM index_state").fetchone()[0],
        }
        if not passages:
            result["note"] = "no stored passage met the relevance threshold"
        return result

    def _callers_banks_in(self, state: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT cert FROM institutions WHERE stalp = %s AND cert = ANY(%s) ORDER BY cert",
            (state, sorted(self.caller.banks)),
        ).fetchall()
        return [row[0] for row in rows]


def _change(values: list, unit: str) -> dict[str, Any] | None:
    """Last value minus first value, so the model never has to subtract.

    Only between the first and last quarter asked for. If either has no value there is no change:
    a missing first quarter must not quietly turn March to September into June to September."""
    if len(values) < 2 or values[0].value is None or values[-1].value is None:
        return None
    first, last = values[0], values[-1]
    change = {
        "from_quarter_end": first.quarter.isoformat(),
        "to_quarter_end": last.quarter.isoformat(),
        "difference": f"{last.value - first.value:+}",
        "difference_unit": "percentage points" if unit == "percent" else unit,
        "percent_change": None,
    }
    if unit != "percent" and first.value != 0:
        change["percent_change"] = f"{_rounded_percent((last.value - first.value) / first.value * 100):+}"
    return change


def _rounded_percent(percent: Decimal) -> Decimal:
    """Two decimal places; more if a change that is not zero would round to zero ("-0.0001", not "no change")."""
    places = Decimal("0.01")
    while percent and not percent.quantize(places, rounding=ROUND_HALF_UP) and places > Decimal("1e-12"):
        places /= 10
    return percent.quantize(places, rounding=ROUND_HALF_UP)


def _refusal(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": code, "message": message}


def _bank(row: tuple) -> dict[str, Any]:
    return {"cert": row[0], "name": row[1], "city": row[2], "state": row[3]}


def _describe(metric) -> dict[str, Any]:
    return {
        "name": metric.name,
        "label": metric.label,
        "definition": metric.definition,
        "formula": metric.formula_text,
        "unit": metric.unit,
        "grain": metric.grain,
    }
