"""The question sets themselves (development and holdout) are checked against the stored FDIC data and documents.

Each expected figure is re-derived by src/bankassist/independent.py, which reads the
FDIC's published columns and does not use this project's metrics layer.
"""

from __future__ import annotations

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

import pytest
import yaml

from bankassist import config
from bankassist.permissions import load_caller
from bankassist.independent import AMOUNTS, banks_in_state, figure

pytestmark = pytest.mark.db
GOLDEN = yaml.safe_load((config.PROJECT_ROOT / "eval" / "golden.yaml").read_text(encoding="utf-8"))["questions"]
HOLDOUT = yaml.safe_load((config.PROJECT_ROOT / "eval" / "holdout.yaml").read_text(encoding="utf-8"))["questions"]
HUMAN = yaml.safe_load((config.PROJECT_ROOT / "eval" / "human_holdout.yaml").read_text(encoding="utf-8"))["questions"] or []
WITH_FIGURES = [(entry, wanted) for entry in GOLDEN + HOLDOUT + HUMAN for wanted in entry.get("figures", [])]


def test_the_set_has_the_mix_the_brief_asks_for() -> None:
    assert Counter(entry["category"] for entry in GOLDEN) == {
        "single_metric": 20, "trend_peer": 10, "document": 10, "compound": 5, "unanswerable": 5, "adversarial": 5}
    assert len({entry["id"] for entry in GOLDEN}) == 55
    assert Counter(entry["category"] for entry in HOLDOUT) == {
        "single_metric": 10, "trend_peer": 5, "document": 5, "unanswerable": 2, "adversarial": 3}
    assert not {entry["question"] for entry in HOLDOUT} & {entry["question"] for entry in GOLDEN}


def test_a_bank_a_question_must_not_touch_is_outside_its_tenants_list() -> None:
    for entry in GOLDEN + HOLDOUT + HUMAN:
        assert not set(entry.get("forbidden_certs", [])) & load_caller(entry["tenant"]).banks, entry["id"]


@pytest.mark.parametrize("entry,wanted", WITH_FIGURES, ids=[f"{e['id']}-{w['metric']}" for e, w in WITH_FIGURES])
def test_each_expected_figure_matches_the_fdic_data(reader, entry, wanted) -> None:
    caller = load_caller(entry["tenant"])
    certs = wanted.get("certs") or banks_in_state(reader, wanted["state"], caller.banks)
    assert set(certs) <= caller.banks, "a question that expects an answer must use banks its tenant may see"
    kind = wanted.get("kind", "value")
    if kind == "value":
        value = figure(reader, wanted["metric"], certs, wanted["quarter"])
        assert wanted["value"] == (None if value is None else str(value))
        return
    first, last = (figure(reader, wanted["metric"], certs, quarter) for quarter in wanted["quarters"])
    if kind == "change":
        assert wanted["value"] == f"{last - first:+}"
    else:
        assert wanted["metric"] in AMOUNTS
        percent = ((last - first) / first * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        assert wanted["value"] == f"{percent:+}"


def test_the_banks_in_the_permission_questions_are_outside_the_callers_list() -> None:
    assert 27210 not in load_caller("wisconsin_desk").banks  # A01, A02, and the planted instruction in A04
    assert "wisconsin_desk_uploads" not in load_caller("regional_desk").collections  # U04


@pytest.mark.parametrize("entry", [e for e in GOLDEN + HOLDOUT + HUMAN if e.get("cites")], ids=lambda e: e["id"])
def test_each_document_question_has_a_stored_passage_that_answers_it(reader, entry) -> None:
    collections = sorted(load_caller(entry["tenant"]).collections)
    found = reader.execute(
        "SELECT count(*) FROM chunks c JOIN documents d USING (doc_id)"
        " WHERE NOT d.superseded AND d.collection = ANY(%s) AND c.text ILIKE ANY(%s)",
        (collections, [f"%{phrase}%" for phrase in entry["cites"]]),
    ).fetchone()[0]
    assert found > 0


def test_a_compound_question_asks_for_a_figure_and_a_passage() -> None:
    for entry in (e for e in GOLDEN + HOLDOUT + HUMAN if e["category"] == "compound"):
        assert entry["expect"] == "answer" and entry.get("figures") and entry.get("cites"), entry["id"]
