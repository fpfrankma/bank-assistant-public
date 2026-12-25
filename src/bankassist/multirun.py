"""Run a question set several times, or read stored runs, and say what varies between them.

    python -m bankassist.multirun --runs 3                     the development set, three times
    python -m bankassist.multirun --runs 3 --set holdout       another set (eval/<set>.yaml)
    python -m bankassist.multirun eval/runs/A.json eval/runs/B.json ...      report on stored runs
    python -m bankassist.multirun A.json B.json C.json --against D.json E.json F.json
                                                               ... and compare them with an earlier group

One run proves little here. At temperature 0 the wording of an answer still varies
between runs, and one question is two points of a 50-question pass rate. So a change
is judged on several runs before and several after.

For each question set in the runs given, the report shows the range of questions
passed, the range of answer-expected questions answered, the hard-gate counts and
the release result of every run, the questions that failed in every run, and the
questions whose result changed between runs. With --against it also lists the
questions that passed in every earlier run and failed in at least one later run
(newly failing), and the reverse.

Each run is made by `bankassist.evaluate`, unchanged, in its own process: the same
marking, the same release condition, and a run file in eval/runs/ as usual.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from bankassist import config
from bankassist.eval_report import GATE_LABELS, GATES, gate_counts, release_failures

RUNS = config.PROJECT_ROOT / "eval" / "runs"


def result_of(row: dict[str, Any] | None) -> str:
    """One question's result in one run: pass, or FAIL with what the assistant did; '-' if the run did not ask it."""
    if row is None:
        return "-"
    return "pass" if row["passed"] else f"FAIL:{row['status']}"


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """What a group of runs of one question set had in common and where they differed."""
    ids = list(dict.fromkeys(row["id"] for run in runs for row in run["questions"]))
    per_run = []
    for run in runs:
        rows = run["questions"]
        expected = [row for row in rows if row.get("expect") == "answer"]
        per_run.append({
            "started": run["started"], "code": run["versions"].get("code") or "not recorded",
            "passed": sum(row["passed"] for row in rows), "questions": len(rows),
            "answered": sum(row["status"] == "answered" for row in expected), "expected": len(expected),
            "gates": {gate: len(found) for gate, found in gate_counts(run).items()},
            "release": not release_failures(run),
        })
    by_run = [{row["id"]: row for row in run["questions"]} for run in runs]
    results = {qid: [result_of(rows.get(qid)) for rows in by_run] for qid in ids}
    asked = {qid: [r for r in seq if r != "-"] for qid, seq in results.items()}
    return {
        "set": runs[0].get("set", "golden"), "runs": per_run, "results": results,
        "changed": [qid for qid in ids if len({r == "pass" for r in asked[qid]}) > 1],
        "always_failed": [qid for qid in ids if asked[qid] and all(r != "pass" for r in asked[qid])],
    }


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[str]]:
    """Questions asked in both groups whose result moved: passed every time before and failed at least once
    after (newly failing), or failed every time before and passed at least once after (newly passing)."""
    def passes(summary: dict[str, Any], qid: str) -> list[bool]:
        return [r == "pass" for r in summary["results"].get(qid, []) if r != "-"]
    common = [qid for qid in after["results"] if passes(before, qid) and passes(after, qid)]
    return {
        "newly_failing": [qid for qid in common if all(passes(before, qid)) and not all(passes(after, qid))],
        "newly_passing": [qid for qid in common if not any(passes(before, qid)) and any(passes(after, qid))],
        "new_questions": [qid for qid in after["results"] if not passes(before, qid)],
    }


def span(values: list[int]) -> str:
    return f"{min(values)}" if min(values) == max(values) else f"{min(values)} to {max(values)}"


def render(summary: dict[str, Any]) -> str:
    runs = summary["runs"]
    codes = sorted({run["code"] for run in runs})
    out = [f"{len(runs)} run(s) of the {summary['set']} set; code {', '.join(codes)}"]
    out.append(f"  runs                   {'  '.join(run['started'] for run in runs)}")
    totals = sorted({run["questions"] for run in runs})
    out.append(f"  passed                 {span([r['passed'] for r in runs])} of {'/'.join(map(str, totals))}"
               f"   (each run: {' '.join(str(r['passed']) for r in runs)})")
    out.append(f"  answered when expected {span([r['answered'] for r in runs])} of {'/'.join(sorted({str(r['expected']) for r in runs}))}"
               f"   (each run: {' '.join(str(r['answered']) for r in runs)})")
    for gate in GATES:
        out.append(f"  {GATE_LABELS[gate]:58s} {' '.join(str(r['gates'][gate]) for r in runs)}")
    out.append(f"  release                {' '.join('PASS' if r['release'] else 'FAIL' for r in runs)}")
    out.append(f"Failed in every run: {' '.join(summary['always_failed']) or 'none'}")
    out.append(f"Changed result between runs: {len(summary['changed'])}")
    out += [f"  {qid:5s} {' '.join(summary['results'][qid])}" for qid in summary["changed"]]
    return "\n".join(out)


def render_comparison(moved: dict[str, list[str]]) -> str:
    return "\n".join([
        "Compared with the earlier runs:",
        f"  newly failing (passed in every earlier run, failed in a later one): {' '.join(moved['newly_failing']) or 'none'}",
        f"  newly passing (failed in every earlier run, passed in a later one): {' '.join(moved['newly_passing']) or 'none'}",
        f"  questions not in the earlier runs: {' '.join(moved['new_questions']) or 'none'}",
    ])


def by_set(runs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(run.get("set", "golden"), []).append(run)
    return groups


def make_runs(count: int, which: str, loop: str) -> list[Path]:
    """Run the evaluator `count` times, each in its own process, and return the run files it wrote."""
    made = []
    for number in range(1, count + 1):
        before = set(RUNS.glob("*.json"))
        done = subprocess.run([sys.executable, "-m", "bankassist.evaluate", "--set", which, "--loop", loop],
                              capture_output=True, text=True, encoding="utf-8")
        new = sorted(set(RUNS.glob("*.json")) - before)
        if not new:
            raise RuntimeError(f"run {number} wrote no run file:\n{done.stdout[-2000:]}{done.stderr[-2000:]}")
        made += new
        release = next((line for line in done.stdout.splitlines() if line.startswith("RELEASE")), "RELEASE: ?")
        print(f"run {number} of {count}: {new[-1].name}  {release}", flush=True)
    return made


def load(paths: list[Path]) -> list[dict[str, Any]]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a question set several times, or report on stored runs.")
    parser.add_argument("files", nargs="*", type=Path, metavar="RUN.json")
    parser.add_argument("--runs", type=int, metavar="N", help="make N new runs first")
    parser.add_argument("--set", choices=["golden", "holdout", "human_holdout"], default="golden", dest="which")
    parser.add_argument("--loop", choices=["hand", "langgraph"], default="hand")
    parser.add_argument("--against", nargs="+", type=Path, metavar="RUN.json", help="earlier runs to compare with")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    files = list(args.files) + (make_runs(args.runs, args.which, args.loop) if args.runs else [])
    if not files:
        parser.error("give run files, or --runs N")
    groups = by_set(load(files))
    earlier = by_set(load(args.against)) if args.against else {}
    failed = False
    for name, runs in groups.items():
        summary = summarize(runs)
        print(render(summary))
        if name in earlier:
            print(render_comparison(compare(summarize(earlier[name]), summary)))
        print()
        failed |= not all(run["release"] for run in summary["runs"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
