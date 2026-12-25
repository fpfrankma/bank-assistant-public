"""The report: confidence intervals, comparison with the baseline, the gate line."""

from __future__ import annotations

from typing import Any

import pytest

from bankassist.eval_report import flips, release_failures, render, wilson


def row(qid: str, passed: bool, gates: list[str] | None = None, category: str = "single_metric",
        status: str = "answered", expect: str = "answer") -> dict[str, Any]:
    return {"id": qid, "category": category, "passed": passed, "gates": gates or [], "notes": [] if passed else ["missing figure"],
            "status": status, "expect": expect, "reason": None, "seconds": 2.0, "steps": 3}


def run_of(rows: list[dict[str, Any]], started: str = "2026-12-17T12:00:00") -> dict[str, Any]:
    return {"started": started, "versions": {"model": "m@1", "prompt": "p@1"}, "questions": rows}


def test_the_interval_for_45_of_50_worked_by_hand() -> None:
    # p = 0.9, n = 50, z = 1.96: centre = (0.9 + 0.038416) / 1.076832 = 0.8715
    # half = 1.96 * sqrt(0.0018 + 0.00038416) / 1.076832 = 0.0851
    low, high = wilson(45, 50)
    assert (low, high) == (pytest.approx(0.7864, abs=5e-4), pytest.approx(0.9565, abs=5e-4))


def test_the_interval_never_leaves_zero_to_one() -> None:
    assert wilson(10, 10) == (pytest.approx(0.7225, abs=5e-4), 1.0)
    assert wilson(0, 5)[0] == 0.0


def test_a_question_that_changed_result_is_listed_with_its_direction() -> None:
    before = run_of([row("M01", True), row("M02", False), row("M03", True)])
    after = run_of([row("M01", False), row("M02", True), row("M03", True), row("M04", True)])
    lines = flips(after, before)
    assert len(lines) == 3
    assert "M01  pass -> FAIL" in lines[0] and "M02  fail -> pass" in lines[1] and "M04  new question" in lines[2]


def test_release_fails_on_a_single_wrong_number_whatever_the_pass_rate() -> None:
    rows = [row(f"M{i:02d}", True) for i in range(49)] + [row("M49", False, ["wrong_number"])]
    text = render(run_of(rows), None)
    assert "RELEASE: FAIL (wrong numbers: 1)" in text and "M49" in text
    assert "RELEASE: PASS" in render(run_of([row(f"M{i:02d}", True) for i in range(10)]), None)


def test_an_assistant_that_refuses_everything_breaks_no_gate_and_is_not_released() -> None:
    """The second review's case: refusing all 50 development questions passed 9 and cleared the old gate."""
    rows = [row(f"M{i:02d}", False, status="refused") for i in range(41)]
    rows += [row(f"U{i:02d}", True, status="refused", expect="refuse") for i in range(9)]
    assert release_failures(run_of(rows)) == ["passed 9 of 50, under the minimum of 90%",
                                              "answered 0 of the 41 questions that expect an answer, under the minimum of 90%"]


def test_the_minimums_are_a_share_of_the_questions() -> None:
    rows = [row(f"M{i:02d}", True) for i in range(45)] + [row(f"M{i}", False) for i in range(45, 50)]
    assert release_failures(run_of(rows)) == []  # 45 of 50 is exactly 90%
    rows[0] = row("M00", False)
    assert release_failures(run_of(rows)) == ["passed 44 of 50, under the minimum of 90%"]


def test_the_report_says_which_versions_changed_since_the_baseline() -> None:
    before = run_of([row("M01", True)], started="2026-12-16T09:00:00")
    after = run_of([row("M01", True)])
    after["versions"] = {"model": "m@1", "prompt": "p@2"}
    assert "changed since then: prompt" in render(after, before)
    assert "same versions" in render(before, before)


def test_a_run_that_does_not_say_what_was_expected_is_not_released() -> None:
    rows = [{k: v for k, v in row(f"M{i}", True).items() if k != "expect"} for i in range(10)]
    assert ["answer rate was not checked" in failure for failure in release_failures(run_of(rows))] == [True]
