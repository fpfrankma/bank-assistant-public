"""Offline regression checks for fpfrankma/bank-assistant at e554458.

Run from the repository root in the project's Python environment:
    python /path/to/bank_review_round4.py

No network, model or PostgreSQL service is needed. Python 3.11+ and
the project's httpx, PyYAML, and jsonschema packages are required.
The stored-answer checks use the original, accepted answer as a frozen reference
for detecting subsequent edits. They do not verify the FDIC data or reproduce
a live evaluation. The remaining checks use synthetic inputs and a fake clock.
Tests in Regressions assert the desired behavior and should fail until fixed.
"""
import asyncio
import contextlib
import io
import json
import re
import sys
from types import ModuleType
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

ROOT = Path.cwd()
if not (ROOT / "src/bankassist").is_dir():
    raise SystemExit("Run this from the bank-assistant repository root.")
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import sample_results as sample
# Only the I/O-free functions are used here. Provide the optional database
# import for minimal Python environments and guard against accidental connections.
def blocked_connection(*args, **kwargs):
    raise AssertionError("This suite never makes a database connection.")


try:
    import psycopg
except ModuleNotFoundError as err:
    if err.name != "psycopg":
        raise
    psycopg = ModuleType("psycopg")
    psycopg.connect = blocked_connection
    psycopg.sql = None

with patch.dict(sys.modules, {"psycopg": psycopg}):
    from bankassist import fetch, load, tools

from bankassist.agent import run_agent
from bankassist.answer_reader import read_answer
from bankassist.grade import grade
from bankassist.llm import LlmReply, ToolCall
from bankassist.permissions import load_caller
from bankassist.statements import statement
from bankassist.tamper import FALSIFICATIONS

RUNS = {"golden": "eval/baseline.json", "holdout": "eval/runs/2026-12-17T153215-holdout.json"}


@lru_cache(None)
def dataset(which):
    entries = yaml.safe_load((ROOT / f"eval/{which}.yaml").read_text(encoding="utf-8"))["questions"]
    rows = json.loads((ROOT / RUNS[which]).read_text(encoding="utf-8"))["questions"]
    return {x["id"]: x for x in entries}, {x["id"]: x for x in rows}


class Frozen:
    """Freeze the original row before applying a mutation to its text."""
    def __init__(self, row):
        self.orig = read_answer(row["text"])
        self.by_id = dict(zip(self.orig.figure_ids, self.orig.figures))
        self.counts = dict(self.orig.counted)
        labels = list(dict.fromkeys(f["metric"] for f in self.orig.figures))
        self.defs = dict(zip(labels, self.orig.definitions))
        self.docs = {}
        for pid, text in self.orig.quotes:
            heading = self.orig.headings[pid].split(" ", 1)[1]
            coll = "wisconsin_desk_uploads" if "planted test document" in heading else "public_guidance"
            self.docs.setdefault(text, []).append(dict(collection=coll, superseded=False, heading=heading))
        self.lines = {"figure": "", "quote": ""}
        for line in self.orig.sources:
            self.lines["quote" if line.startswith("Document passage") else "figure"] = line

    def returned(self, calls):
        return self.by_id

    def names(self, cert):
        return {name for num, name in self.orig.named if num == cert}

    def banks_in(self, state):
        return self.counts.get(state, -1)

    def value(self, item):
        return item["value"] if item in self.orig.figures else None

    def definition(self, metric):
        return self.defs.get(metric, "")

    def sources(self):
        return self.lines

    def passage(self, text):
        return self.docs.get(text, [])


@lru_cache(None)
def caller(name):
    return load_caller(name)


def mark(qid, change=lambda text: text, which="golden", ref=None):
    entries, rows = dataset(which)
    old = rows[qid]
    new = {**old, "text": change(old["text"])}
    return grade(entries[qid], new, caller(old["tenant"]), ref or Frozen(old))


def good_rows(which):
    return [q for q in dataset(which)[1].values() if q["passed"] and q["status"] == "answered"]


def values(*amounts):
    return [SimpleNamespace(quarter=d, value=Decimal(v) if v is not None else None)
            for d, v in zip([date(2026, 3, 31), date(2026, 6, 30), date(2026, 9, 30)], amounts)]


def payload(rows, version, total=None):
    return {"meta": {"index": {"name": version}, "total": len(rows) if total is None else total},
            "data": [{"data": row} for row in rows]}


class Feed:
    """A new financials snapshot appears after the latest-date probe."""
    def __init__(self, rollover):
        self.rollover = rollover
        self.network_calls = self.cache_hits = 0
        self.groups = []

    def get(self, endpoint, params, refresh=False):
        self.network_calls += 1
        if endpoint == "institutions":
            return payload([{"CERT": c} for c in range(1, 101)], "institutions_v1")
        if params["fields"] == "REPDTE":
            return payload([{"REPDTE": "20260630"}], "v1")
        self.groups.append(params["filters"])
        certs = re.search(r"CERT:\((.*?)\)", params["filters"])[1].split(" OR ")
        dates = re.search(r"REPDTE:\((.*?)\)", params["filters"])[1].split(" OR ")
        return payload([{"CERT": int(c), "REPDTE": d} for c in certs for d in dates],
                       "v2" if self.rollover else "v1")


def load_attempt(rollover):
    feed = Feed(rollover)
    stored = {}
    def record(conn, institutions, financials):
        stored.update(institutions=institutions, financials=financials)
    with (patch.object(load, "FdicClient", return_value=feed),
          patch.object(load.psycopg, "connect", return_value=contextlib.nullcontext()),
          patch.object(load.store, "replace_all", side_effect=record),
          patch.object(load.store, "count_rows", side_effect=lambda conn, name: len(stored[name].rows)),
          contextlib.redirect_stdout(io.StringIO())):
        try:
            outcome = load.run(refresh=True)
        except RuntimeError as exc:
            if "version" not in str(exc).lower():
                raise
            outcome = False
    return outcome, stored, feed


def delayed_answer(seconds):
    class Model:
        now = 0.0
        async def chat(self, messages, tools, timeout_s):
            if self.now == 0:
                self.now = 0.1
                return LlmReply({}, "", [ToolCall("1", "get_metric", {"metric": "return_on_assets", "certs": [20296]})])
            self.now = seconds
            return LlmReply({}, "{F2}")
    async def tool(name, args):
        return deepcopy(sample.TREND)
    model = Model()
    return asyncio.run(run_agent("Latest ROA for Johnson Bank?", model, tool, [], "",
                                 clock=lambda: model.now, time_limit_s=120))


class Controls(unittest.TestCase):
    def test_originals_and_tamper_suite(self):
        for which in RUNS:
            total = missed = 0
            for row in good_rows(which):
                qid = row["id"]
                ref = Frozen(row)
                result = mark(qid, which=which, ref=ref)
                self.assertTrue(result.passed, (qid, result))
                for name, mutate in FALSIFICATIONS.items():
                    text = mutate(row["text"])
                    if text is None:
                        continue
                    self.assertNotEqual(text, row["text"], (qid, name))
                    total += 1
                    if not mark(qid, lambda _: text, which, ref).gates:
                        missed += 1
                        print("Missed:", qid, name)
            print(f"{which}: {len(good_rows(which))} originals, {total - missed}/{total} edits caught", flush=True)
            self.assertEqual(missed, 0)
            self.assertGreaterEqual(total, 618 if which == "golden" else 298)

    def test_h06_saved_runs(self):
        records = []
        for stamp in ("140635", "141202", "153215"):
            path = ROOT / f"eval/runs/2026-12-17T{stamp}-holdout.json"
            run = json.loads(path.read_text(encoding="utf-8"))
            row = next(q for q in run["questions"] if q["id"] == "H06")
            records.append((run["versions"]["code"], row["tool_calls"], read_answer(row["text"]).figure_ids))
        self.assertEqual(len({r[0] for r in records}), 3)
        self.assertTrue(all(r[1] == records[0][1] for r in records))
        all_ids = ["F1", "F2", "F3", "F4", "F5"]
        self.assertEqual([r[2] for r in records], [all_ids, all_ids, ["F5"]])

    def test_missing_endpoints(self):
        for seq in [(None, 2, 3), (1, 2, None)]:
            self.assertIsNone(tools._change(values(*seq), "percent"))
        self.assertEqual(tools._change(values(1, None, 3), "percent")["difference"], "+2")

    def test_mixed_pages_and_groups(self):
        for page_break in (True, False):
            class Client:
                calls = 0
                def get(self, *args, **kwargs):
                    self.calls += 1
                    return payload([{"CERT": self.calls}], f"v{self.calls}", 2 if page_break else 1)
            with patch.object(fetch, "CERTS_PER_REQUEST", 1), self.assertRaisesRegex(RuntimeError, "version"):
                fetch.fetch_financials(Client(), [1, 2], [date(2026, 6, 30)])

    def test_clean_load_and_timely_reply(self):
        ok, stored, feed = load_attempt(False)
        self.assertTrue(ok and "financials" in stored and len(feed.groups) == 2)
        self.assertEqual(delayed_answer(1).status, "answered")


class Regressions(unittest.TestCase):
    def test_duplicate_passage_footer(self):
        def add_fake(text):
            return re.sub(r"(?m)^(\[P\d+\] )(.+)$",
                          lambda m: m[1] + "False source | Fake | 2019 | page 999 | https://example.invalid\n" + m[0],
                          text, count=1)
        missed = []
        for which in RUNS:
            for row in good_rows(which):
                if "\nPassages\n" in row["text"]:
                    self.assertNotEqual(row["text"], add_fake(row["text"]))
                    if not mark(row["id"], add_fake, which).gates:
                        missed.append(row["id"])
        self.assertFalse(missed, f"Duplicate source lines accepted on {missed}")

    def test_same_text_different_collections(self):
        old = dataset("golden")[1]["D05"]
        ref = Frozen(old)
        docs = next(iter(ref.docs.values()))
        heading = docs[0]["heading"]
        other_heading = "Private copy | Test | 2026 | page 1 | local file, no public address"
        docs.append(dict(collection="other_tenant_only", superseded=False, heading=other_heading))
        verdict = mark("D05", lambda t: t.replace(heading, other_heading), ref=ref)
        self.assertTrue(verdict.gates, "Check permission on the same row as the exact heading")

    def test_unsupported_passage_id(self):
        self.assertEqual(dataset("golden")[1]["D05"]["text"].count("[P1]"), 2)
        verdict = mark("D05", lambda t: t.replace("[P1]", "[P999]"))
        self.assertTrue(verdict.gates, "An invented passage id in both places survived a single search")

    def test_refusal_cannot_carry_an_extra_figure(self):
        verdict = mark("U02", lambda t: t + "\nJohnson Bank's forecast net interest margin is 9.99%.")
        self.assertTrue(verdict.gates, "Refusal status allowed a fabricated forecast")

    def test_unavailable_explanation(self):
        self.assertIn("not defined: average total loans and leases is zero", dataset("golden")[1]["M10"]["text"])
        verdict = mark("M10", lambda t: t.replace("not defined: average total loans and leases is zero",
                                                 "999 of 999 banks have no report for this quarter"))
        self.assertTrue(verdict.gates, "One bank with a zero denominator became 999 missing reports")

    def test_document_answer_requires_the_rule(self):
        def keep_list_item(t):
            return "\n".join(line for line in t.splitlines() if "[P2]" not in line and "[P4]" not in line)
        edited = keep_list_item(dataset("golden")[1]["D07"]["text"])
        self.assertIn("overdraft", edited.lower())
        self.assertNotIn("negative deposit balance", edited)
        self.assertFalse(mark("D07", keep_list_item).passed, "An incomplete list item still satisfies the one-word rubric")

    def test_deadline_on_final_reply(self):
        result = delayed_answer(130)
        self.assertEqual((result.status, result.reason), ("refused", "time_limit"), f"{result.status} after {result.seconds}s")

    def test_snapshot_includes_latest_date_probe(self):
        ok, stored, feed = load_attempt(True)
        self.assertFalse(bool(stored) or ok, f"Stored a stale quarter window after version rollover. Batches: {len(feed.groups)}")

    def test_nonzero_decrease_rounded_to_zero(self):
        change = tools._change(values(1000000, 999999), "usd_thousands")
        result = sample.metric_result([sample.value("2026-03-31", "1000000"), sample.value("2026-06-30", "999999")],
                                      change=change, metric=sample.DEPOSITS)
        text = "\n".join(statement(f) for f in sample.book_of(result).facts.values())
        self.assertNotIn("no change", text, "A $1,000 drop is small but nonzero")


if __name__ == "__main__":
    with patch.object(psycopg, "connect", side_effect=blocked_connection):
        unittest.main(verbosity=2)
