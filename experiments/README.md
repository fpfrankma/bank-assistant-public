# Experiments not adopted

## operation-and-period.patch (2026-12-17)

The third review proposed a structured request ("metric, operation, institution, period")
and limiting the eligible results to it, after holdout question H06 ("full-year ROA for
2025") was answered with the change over 2025 instead of the value at 2025-12-31.

The patch adds to `get_metric` a required `operation` ("value" or "change": only that kind
of figure comes back) and makes `end_quarter` required ("latest" or a date, no default).
Prompt v3 unchanged. It was written against commit 566f1fe of 2026-12-17 and does not apply to later code:
`git worktree add ../structured 566f1fe`, then in that folder `git apply` with the full path of this patch.
In it, the test that bad arguments are refused leaves out the new required fields, so all nine of its cases
are refused for that reason and no longer test what they name.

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

## Prompt v9: the passage instruction made to match the code (2026-12-19)

`prompts/system_v9_not_adopted.txt` is v3 with only rule 5 changed. v3 asks for each passage "in your own plain words" and for its numbers as `{N7}`. Since the second review those words are discarded and the passage is quoted whole, so v9 asks only that a sentence end with the id of each passage that answers the question. To try it, point `SYSTEM_PROMPT_FILE` in `src/bankassist/config.py` at the file.

| Prompt | Development set (55), three runs each | Questions that moved |
| --- | --- | --- |
| v3 (released) | 53, 53, 53, release pass (2026-12-19T135936 to T140607) | |
| v9 | 51, 51, 51, release pass (2026-12-19T141349 to T142001) | D03 and D09 newly failing in all three runs |

Adoption needed the release condition over three runs and no question newly failing. With v9 the model cited a passage without the time limit for D03, and for D09 it refused without searching, calling "estimated uninsured deposits" an unlisted metric. Not adopted.

## Glossary-entry passages, tried in a copy of the database (2026-12-19): adopted

Recorded here only for how it was measured: a copy of the database (`CREATE DATABASE ... TEMPLATE bank`) was given the new passages, the evaluation ran against it with `BANK_READER_DSN`, and the live index was rebuilt only after three runs held the release condition. See DESIGN.md, experiment 3.
