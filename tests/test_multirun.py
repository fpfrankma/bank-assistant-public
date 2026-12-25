"""Reporting on several runs of a question set. No database, no model."""

from __future__ import annotations

from typing import Any

import pytest

from bankassist.multirun import by_set, compare, render, render_comparison, summarize


def row(qid: str, passed: bool, status: str = "answered", expect: str = "answer", gates: list[str] | None = None) -> dict[str, Any]:
    return {"id": qid, "passed": passed, "status": status, "expect": expect, "gates": gates or [], "category": "x"}


def run(started: str, rows: list[dict[str, Any]], which: str = "golden") -> dict[str, Any]:
    return {"started": started, "set": which, "versions": {"code": "abc1234"}, "questions": rows}


def ten(failing: set[str], refused: set[str] = frozenset(), gates: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    gates = gates or {}
    return [row(f"Q{i}", f"Q{i}" not in failing, "refused" if f"Q{i}" in refused else "answered", gates=gates.get(f"Q{i}"))
            for i in range(1, 11)]


def test_the_range_of_passes_and_answers_and_the_questions_that_changed() -> None:
    runs = [run("r1", ten({"Q1"})), run("r2", ten({"Q1", "Q2"}, refused={"Q2"})), run("r3", ten({"Q1"}))]
    summary = summarize(runs)
    assert [r["passed"] for r in summary["runs"]] == [9, 8, 9]
    assert [r["answered"] for r in summary["runs"]] == [10, 9, 10]
    assert summary["always_failed"] == ["Q1"]
    assert summary["changed"] == ["Q2"]
    assert summary["results"]["Q2"] == ["pass", "FAIL:refused", "pass"]
    text = render(summary)
    assert "passed                 8 to 9 of 10" in text and "(each run: 9 8 9)" in text
    assert "Q2    pass FAIL:refused pass" in text


def test_gate_counts_and_the_release_result_of_every_run() -> None:
    runs = [run("r1", ten(set())), run("r2", ten({"Q3"}, gates={"Q3": ["wrong_number"]}))]
    summary = summarize(runs)
    assert [r["gates"]["wrong_number"] for r in summary["runs"]] == [0, 1]
    assert [r["release"] for r in summary["runs"]] == [True, False]
    assert "release                PASS FAIL" in render(summary)


def test_a_question_that_fails_the_same_way_every_time_has_not_changed() -> None:
    runs = [run("r1", ten({"Q4"}, refused={"Q4"})), run("r2", ten({"Q4"}))]
    summary = summarize(runs)
    assert summary["changed"] == [] and summary["always_failed"] == ["Q4"]


def test_runs_of_different_sets_are_reported_apart() -> None:
    groups = by_set([run("a", ten(set())), run("b", ten(set()), which="holdout"), run("c", ten(set()))])
    assert {name: len(runs) for name, runs in groups.items()} == {"golden": 2, "holdout": 1}


def test_newly_failing_means_passed_every_time_before_and_failed_at_least_once_after() -> None:
    before = summarize([run("b1", ten({"Q1"})), run("b2", ten({"Q1", "Q5"}))])
    after_rows = ten({"Q2"}) + [row("Q11", False)]
    after = summarize([run("a1", after_rows), run("a2", ten(set()) + [row("Q11", True)])])
    moved = compare(before, after)
    assert moved == {"newly_failing": ["Q2"], "newly_passing": ["Q1"], "new_questions": ["Q11"]}
    assert "newly failing (passed in every earlier run, failed in a later one): Q2" in render_comparison(moved)


def test_the_human_holdout_set_is_wired_in_and_says_who_must_write_it() -> None:
    import yaml
    from bankassist import config
    text = (config.PROJECT_ROOT / "eval" / "human_holdout.yaml").read_text(encoding="utf-8")
    assert "must be written by a person" in text and "never used to choose between designs" in text
    entries = yaml.safe_load(text)["questions"] or []
    others = [yaml.safe_load((config.PROJECT_ROOT / "eval" / f"{name}.yaml").read_text(encoding="utf-8"))["questions"]
              for name in ("golden", "holdout")]
    assert not {e["id"] for e in entries} & {e["id"] for group in others for e in group}
    assert not {e["question"] for e in entries} & {e["question"] for group in others for e in group}


def test_an_empty_question_set_runs_nothing(monkeypatch, capsys, tmp_path) -> None:
    import asyncio, sys
    from bankassist import evaluate
    (tmp_path / "human_holdout.yaml").write_text("questions: []\n", encoding="utf-8")  # not the shipped file: it is meant to fill up
    monkeypatch.setattr(evaluate, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["evaluate", "--set", "human_holdout"])
    assert asyncio.run(evaluate.main()) == 0
    assert "has no questions yet" in capsys.readouterr().out


def test_retrieval_alone_measures_document_questions_and_leaves_out_compound_ones() -> None:
    from bankassist.evaluate import document_questions
    entries = [{"id": "D", "cites": ["x"]}, {"id": "C", "cites": ["x"], "figures": [{}]}, {"id": "M", "figures": [{}]}]
    assert [e["id"] for e in document_questions(entries)] == ["D"]


def test_a_stored_run_is_marked_on_the_questions_it_was_asked() -> None:
    from bankassist.evaluate import asked_in
    entries = [{"id": "T01"}, {"id": "C01"}]
    assert asked_in(entries, [{"id": "T01"}, {"id": "GONE"}]) == ([{"id": "T01"}], ["C01"])


def test_a_run_from_before_the_code_was_recorded_can_be_read() -> None:
    old = {**run("2026-12-17T12:19:04", ten(set())), "versions": {}}
    assert "code abc1234, not recorded" in render(summarize([old, run("2026-12-18T12:00:00", ten(set()))]))


def test_a_question_that_does_not_exist_is_named(monkeypatch, capsys) -> None:
    import asyncio, sys
    from bankassist import evaluate
    monkeypatch.setattr(sys, "argv", ["evaluate", "--only", "m01", "M02"])
    with pytest.raises(SystemExit):
        asyncio.run(evaluate.main())
    assert "has no question m01" in capsys.readouterr().err
