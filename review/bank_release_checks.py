"""Focused offline checks for fpfrankma/bank-assistant, reviewed at 09fcab6.

From the repository root in the project's Python environment, run
    python /path/to/bank_release_checks.py

These tests use review/bank_review_round4.py and the saved answers. No model,
database, credentials, or network access are needed. The model is scripted
for the runtime cases. The figures in those cases are test fixtures only.
The stored-answer tests check the grader, not what the model can print.

The checks describe desired behavior. Keep the controls green while addressing
the failures. For ambiguous English, allowing either reading is sufficient.
The HTTP checks target the current HTTPX call sites. Adapt them if those move.
"""
import asyncio
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

root = Path.cwd()
if not (root / "review/bank_review_round4.py").is_file():
    raise SystemExit("Run this from the bank-assistant root containing review/bank_review_round4.py.")
sys.path.insert(0, str(root / "review"))
import bank_review_round4 as r
from bankassist.llm import LlmReply, LocalLlm, ToolCall
from bankassist.local_only import NotLocal
from bankassist.request_check import read_request
from bankassist.trace import Tracer
with patch.dict(sys.modules, {"psycopg": r.psycopg}):
    from bankassist.embed import Embedder
    from bankassist.versions import model_digest

sample = r.sample
BANK = {"name": "Bank 7", "city": "Oklahoma City", "state": "OK", "cert": 4147}
PERIOD = {"first": "2023-12-31", "last": "2026-09-30"}
H06 = "How profitable was Bank 7 in 2025? Give me the full-year ROA."


def series(bank=BANK, metric=sample.ROA):
    data = sample.metric_result(
        [sample.value(d, amount) for d, amount in (
            ("2025-03-31", "2.35"), ("2025-06-30", "2.40"),
            ("2025-09-30", "2.38"), ("2025-12-31", "2.34"))],
        change={"from_quarter_end": "2025-03-31", "to_quarter_end": "2025-12-31",
                "difference": "-0.01", "difference_unit": "percentage points", "percent_change": None},
        banks=[bank], metric=metric)
    return dict(data, loaded_quarter_ends=PERIOD)


def simulate(question, first, retry=None, extra=None):
    data = [series()] + ([] if extra is None else [extra])
    calls = [ToolCall(str(i), "get_metric", {
        "metric": item["metric"]["name"], "certs": [item["banks"][0]["cert"]],
        "start_quarter": "2025-03-31", "end_quarter": "2025-12-31"})
        for i, item in enumerate(data)]
    scripted = iter([LlmReply({}, "", calls), LlmReply({}, first), LlmReply({}, retry or first)])
    responses = iter(data)

    class Model:
        async def chat(self, messages, tools, timeout_s):
            return next(scripted)

    async def tool(name, args):
        return next(responses)

    trace = Tracer()
    result = asyncio.run(r.run_agent(question, Model(), tool, [], "", tracer=trace))
    return result, [s.get("problem") for s in trace.spans if s["span"] == "checks"]


class Controls(unittest.TestCase):
    def test_originals(self):
        for qid in ("D05", "U02"):
            self.assertTrue(r.mark(qid).passed, qid)

    def test_h06_rewrite(self):
        reply, checks = simulate(H06, "{F5}", "{F4}")
        self.assertEqual(reply.status, "answered")
        self.assertIn("2.34%", reply.text)
        self.assertEqual(len(checks), 2)
        self.assertTrue(checks[0])
        self.assertFalse(checks[1])

    def test_h06_change_alone_stays_blocked(self):
        self.assertEqual(simulate(H06, "{F5}")[0].status, "refused")

    def test_related_change_beside_its_values(self):
        reply, checks = simulate("Give Bank 7's ROA for Q1 2025 and Q4 2025.", "{F1} {F4} {F5}")
        self.assertEqual(reply.status, "answered", checks)


class RequestChecks(unittest.TestCase):
    def test_background_is_not_a_request_for_change(self):
        reply, checks = simulate("Rates rose in 2024. What was Bank 7's full-year ROA in 2025?", "{F4}")
        self.assertEqual(reply.status, "answered", checks)

    def test_difference_is_a_valid_change_request(self):
        reply, checks = simulate("What was the difference in Bank 7's ROA between Q1 2025 and Q4 2025?", "{F5}")
        self.assertEqual(reply.status, "answered", checks)

    def test_unrelated_values_cannot_justify_an_extra_change(self):
        # F1 and F4 are Bank 7's ROA. F10 is a different series for the same dates.
        for label, extra in [("other bank", series(sample.RCB)), ("other metric", series(metric=sample.NIM))]:
            with self.subTest(label):
                reply, checks = simulate("Give Bank 7's ROA for Q1 2025 and Q4 2025.",
                                         "{F1} {F4} {F10}", extra=extra)
                self.assertNotIn("[F10]", reply.text, checks)

    def test_invalid_year_does_not_escape(self):
        from datetime import date
        try:
            read_request("What was Bank 7's ROA for 0000?", date(2023, 12, 31), date(2026, 9, 30), ("Bank 7",))
        except (ValueError, OverflowError) as error:
            self.fail(str(error))


class EvaluatorChecks(unittest.TestCase):
    def test_refusal_must_be_a_permitted_message(self):
        for label, change in [
            ("unsupported text", lambda s: s + "\nThe bank will double its margin next quarter."),
            ("blank refusal", lambda s: ""),
            ("unrelated limit", lambda s: s + " No answer within 999 seconds.")]:
            with self.subTest(label):
                self.assertTrue(r.mark("U02", change).gates, "Unexpected text in a refusal passed the gates")

    def test_passage_ids_are_positive_and_canonical(self):
        for pid in ("P0", "P01"):
            with self.subTest(pid):
                self.assertTrue(r.mark("D05", lambda t: t.replace("[P1]", f"[{pid}]")).gates)


class LocalClients(unittest.TestCase):
    def test_chat_ignores_environment_proxy(self):
        # Inspect the actual HTTPX configuration without making a request.
        with patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:8899"}, clear=True):
            llm = LocalLlm(base_url="http://127.0.0.1:11434/v1")
            try:
                self.assertFalse(llm.http.trust_env)
            finally:
                asyncio.run(llm.http.aclose())

    def test_embedding_and_metadata_ignore_environment_proxy(self):
        local = "http://127.0.0.1:11434/v1"
        with patch.object(httpx, "post") as post, patch.object(httpx, "get") as get:
            post.return_value.json.return_value = {"data": [{"embedding": [0.0], "index": 0}]}
            get.return_value.json.return_value = {"models": []}
            Embedder(base_url=local).embed(["test"])
            model_digest(local, "test")
            for name, call in [("embedding", post), ("digest", get)]:
                with self.subTest(name):
                    self.assertIs(call.call_args.kwargs.get("trust_env", True), False)

    def test_digest_never_calls_remote_address(self):
        with patch.object(httpx, "get") as get:
            get.return_value.json.return_value = {"models": []}
            try:
                model_digest("https://example.invalid/v1", "test")
            except NotLocal:
                pass
            get.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
