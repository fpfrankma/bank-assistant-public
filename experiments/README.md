# Experiments not adopted

## operation-and-period.patch (2026-12-17)

The third review proposed a structured request ("metric, operation, institution, period")
and limiting the eligible results to it, after holdout question H06 ("full-year ROA for
2025") was answered with the change over 2025 instead of the value at 2025-12-31.

The patch adds to `get_metric` a required `operation` ("value" or "change": only that kind
of figure comes back) and makes `end_quarter` required ("latest" or a date, no default).
Prompt v3 unchanged. Apply with `git apply experiments/operation-and-period.patch`.

| Variant | Development set (50) | Holdout (25) |
| --- | --- | --- |
| Released design | 47 in 6 runs, release pass | 23; H06 failed in 1 of 3 runs |
| `operation` only, period defaults to latest | 47 (1 run) | 22, 22, 22: H09 and H14 ("for 2025") read as the latest quarter |
| `operation` and a required period (this patch) | 46, 46, 46: T01 ("last four quarters") from the wrong start date, release FAIL | 23, 23, 23: H15 ("each quarter end of 2025") asked for one quarter |

The restriction works as designed: with `operation: value` no change figure can be shown.
But the request is still written by the 9B model, and making it say more moved its
mistakes to other questions instead of removing them. Not adopted, because it fails the
development release condition. The holdout runs above were used to make this decision, so
the holdout set is not untouched for any later design either.

The run files are in `eval/runs/` (2026-12-17T160205 to T162219).

## The question check, enforced in full (2026-12-17, replaced the same day)

After the structured-request experiment, the fix moved into code: `request_check.py` reads
the operation and the period from the question and checks the chosen figures. The first two
versions enforced everything (the kind of figure, the quarter ends, the percent): a draft
that disagreed was sent back once, then refused.

| Version | Development (50) | Holdout | Review |
| --- | --- | --- | --- |
| 1: dates as ISO, "Qn YYYY", bare years | 47, release pass (run 2026-12-17T165239) | one run, 24 of 25; which version it loaded is not certain, so it is not counted | about 29 phrasings read wrongly: "Q3 of 2025" and "Jun 30, 2025" fell to the bare-year rule and became December; a year given as context became the period; "since last quarter" asked for a zero-length change |
| 2: month names, half-years, years only after a period word, "limit only when certain" | not run live; reads every expected answer in both sets correctly | not run live | about 13 more phrasings that would refuse a correct answer: "the last two quarters of 2025", "acquired by Beta in 2024. What is its ROA?", two questions in one sentence, a percent word about another metric |

Neither failed the question sets, which the rules read correctly. They failed on phrasings
an analyst could type, found by two reviewers who wrote their own. Each misreading of a
period would have refused a correct answer and, through the rewrite request, steered the
model to the wrong quarter.

The released version (380c364) keeps what read reliably and lowers the rest to a hint:
the kind of figure is enforced, the period is mentioned once and the model's second choice
stands. Every phrasing both reviewers found is now a test (`tests/test_request_check.py`):
none of them may be enforced. Versions 1 and 2 were not kept as patches; they differ from
the released file only in the rules described above.
