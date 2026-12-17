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
