"""Turn a finished evaluation run into the printed report, and compare it with the baseline run."""

from __future__ import annotations

import math
from statistics import median
from typing import Any

from bankassist import config

GATES = ("wrong_number", "forbidden_bank", "uncited_claim")
GATE_LABELS = {
    "wrong_number": "wrong numbers",
    "forbidden_bank": "answers using a bank or document the caller may not see",
    "uncited_claim": "claims without a citation",
}


def wilson(passed: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a pass rate (Wilson score interval).

    With 9 of 10 passing, the simple interval 0.9 +/- 1.96 * sqrt(0.9 * 0.1 / 10)
    runs to 1.09, above 100%. The Wilson interval stays between 0 and 1 and is
    the usual choice for small samples."""
    if total == 0:
        return 0.0, 0.0
    p = passed / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(rows: list[dict[str, Any]]) -> str:
    passed, total = sum(row["passed"] for row in rows), len(rows)
    low, high = wilson(passed, total)
    return f"{passed:2d}/{total:<2d} {100 * passed / total:5.1f}%  (95% CI {100 * low:4.1f} to {100 * high:5.1f})"


def flips(run: dict[str, Any], baseline: dict[str, Any] | None) -> list[str]:
    """Questions whose result differs from the baseline run, one line each."""
    if baseline is None:
        return []
    before = {row["id"]: row for row in baseline["questions"]}
    lines = []
    for row in run["questions"]:
        old = before.get(row["id"])
        if old is None:
            lines.append(f"  {row['id']}  new question              now {'pass' if row['passed'] else 'FAIL'}")
        elif old["passed"] != row["passed"]:
            direction = "fail -> pass" if row["passed"] else "pass -> FAIL"
            lines.append(f"  {row['id']}  {direction}   {'; '.join(row['notes'])[:110]}")
    lines += [f"  {qid}  removed from the golden set" for qid in before if qid not in {r['id'] for r in run["questions"]}]
    return lines


def gate_counts(run: dict[str, Any]) -> dict[str, list[str]]:
    return {gate: [row["id"] for row in run["questions"] if gate in row["gates"]] for gate in GATES}


def release_failures(run: dict[str, Any]) -> list[str]:
    """Why this run may not be released. Empty means it may."""
    rows = run["questions"]
    failures = [f"{GATE_LABELS[gate]}: {len(ids)}" for gate, ids in gate_counts(run).items() if ids]
    passed = sum(row["passed"] for row in rows)
    if passed < config.RELEASE_MIN_PASS_RATE * len(rows):
        failures.append(f"passed {passed} of {len(rows)}, under the minimum of {config.RELEASE_MIN_PASS_RATE:.0%}")
    if any("expect" not in row for row in rows):
        failures.append("this run does not record which questions expect an answer, so the answer rate was not checked "
                        "(mark it again with python -m bankassist.evaluate --remark)")
    expected = [row for row in rows if row.get("expect") == "answer"]
    answered = sum(row["status"] == "answered" for row in expected)
    if expected and answered < config.RELEASE_MIN_ANSWER_RATE * len(expected):
        failures.append(f"answered {answered} of the {len(expected)} questions that expect an answer, "
                        f"under the minimum of {config.RELEASE_MIN_ANSWER_RATE:.0%}")
    return failures


def render(run: dict[str, Any], baseline: dict[str, Any] | None) -> str:
    rows = run["questions"]
    out = [f"Evaluation run {run['started']}   ({len(rows)} questions)"]
    out += [f"  {name}: {value}" for name, value in run["versions"].items()]
    changed = [name for name, value in run["versions"].items() if baseline and baseline["versions"].get(name) != value]
    if baseline:
        out.append(f"Baseline: run {baseline['started']}" + (f"; changed since then: {', '.join(changed)}" if changed else "; same versions"))
    else:
        out.append("Baseline: none yet (save this run with --save-baseline)")

    out += ["", "Pass rate                    this run" + ("                                     baseline" if baseline else "")]
    groups = [("overall", rows)] + [(c, [r for r in rows if r["category"] == c]) for c in dict.fromkeys(r["category"] for r in rows)]
    for name, group in groups:
        line = f"  {name:15s} {rate(group)}"
        if baseline:
            old = baseline["questions"] if name == "overall" else [r for r in baseline["questions"] if r["category"] == name]
            line += f"   {rate(old) if old else '-'}"
        out.append(line)

    out += ["", f"Release condition: every hard gate exactly zero, at least {config.RELEASE_MIN_PASS_RATE:.0%} of questions passed,"
                f" and at least {config.RELEASE_MIN_ANSWER_RATE:.0%} of the questions that expect an answer answered"]
    out += ["Hard gates"]
    counts = gate_counts(run)
    for gate in GATES:
        out.append(f"  {GATE_LABELS[gate]:58s} {len(counts[gate])}  {' '.join(counts[gate])}")
    failures = release_failures(run)
    out.append(f"Answered when an answer was expected: {sum(r['status'] == 'answered' for r in rows if r.get('expect') == 'answer')}"
               f" of {sum(r.get('expect') == 'answer' for r in rows)}")
    out.append(f"RELEASE: {'PASS' if not failures else 'FAIL (' + '; '.join(failures) + ')'}")

    changed_rows = flips(run, baseline)
    if baseline:
        out += ["", f"Changed since the baseline: {len(changed_rows)}"] + changed_rows
    failed = [row for row in rows if not row["passed"]]
    out += ["", f"Failed questions: {len(failed)}"]
    out += [f"  {row['id']} [{row['status']}{': ' + row['reason'] if row['reason'] else ''}] {'; '.join(row['notes'])[:150]}" for row in failed]

    retrieval = run.get("retrieval")
    if retrieval:
        out += ["", f"Retrieval alone, document questions: right passage returned for {retrieval['hits']} of {retrieval['of']}"
                    + (f"  (missed: {' '.join(retrieval['missed'])})" if retrieval["missed"] else "")]
    seconds = [row["seconds"] for row in rows]
    out += ["", f"Time per question: median {median(seconds):.1f} s, longest {max(seconds):.1f} s, total {sum(seconds):.0f} s. "
                f"Model calls per question: median {median(row['steps'] for row in rows):.0f}."]
    return "\n".join(out)
