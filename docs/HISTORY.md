# Engineering history

The project was built in eight stages from [SPECIFICATION.md](SPECIFICATION.md), then revised after five independent reviews, all on 2026-12-17. This file records each review's findings and what was done, the design decisions, the open items, and the measurement log. The stage-by-stage design notes are in [DESIGN.md](DESIGN.md).

Commit ids of 2026-12-17, here and in the evaluation run files, refer to the history before it was rewritten at release; [COMMIT_MAP.md](COMMIT_MAP.md) gives the new id for each. Later ids are this repository's own.

The code was written by Claude (an AI coding assistant) through Claude Code. The reviews were independent: each reviewer read the repository and reported findings, and each finding was reproduced before it was fixed.

| Stage | Build | Status |
| --- | --- | --- |
| 1 | Loader: fetch, cache and store institutions and financials | Done 2026-12-17 |
| 2 | Metrics layer: definitions file, validation, query builder | Done 2026-12-17 |
| 3 | Tools and MCP server with permission checks | Done 2026-12-17 |
| 4 | Agent loop, written by hand, with the number post-check | Done 2026-12-17 |
| 5 | Document retrieval: chunking, hybrid search, threshold, re-ranker, citations | Done 2026-12-17 |
| 6 | Evaluation harness and release gate | Done 2026-12-17 |
| 7 | Tracing, and measured serving numbers | Done 2026-12-17 |
| 8 | Optional: rebuild the stage 4 loop in LangGraph | Done 2026-12-17 |
| Review | Answer the independent review: runtime, evaluator, holdout | Done 2026-12-17 |
| Review 2 | Quote documents; close evaluator blind spots; release minimum; data safeguards | Done 2026-12-17 |
| Review 3 | Six edge cases closed; structured-request experiment measured, not adopted | Done 2026-12-17 |
| Review 4 | Nine findings fixed; seven more of the same kinds found and fixed; H06 closed by a code reading of the question | Done 2026-12-17 (380c364) |
| Release | Public documentation, pinned dependencies, offline CI, a clean-checkout test fix; every evaluation rerun on 0a68fad | Done 2026-12-17 |
| Release review | Nine findings fixed; database tests made safe; every evaluation rerun on 8221dd0 | Done 2026-12-17 |
| Five experiments | Multi-run reporting, compound questions, retrieval misses, the prompt's passage instruction, U04 | 2026-12-19, see below |

## The independent review of 2026-12-17: what was found and what was done

Only a summary of the review's three findings reached Claude; the full text did not. If it says more, it has not been answered.

| Finding | Reproduced? | What was done | Measured result |
| --- | --- | --- | --- |
| The evaluator passed an answer with its conclusion reversed | Yes: 5 of 5 falsified copies of one answer passed | The evaluator reads the answer text (`answer_reader.py`, `grade.py`, `reference.py`). `tamper.py` falsifies correct answers to test it | 409 false copies of 40 correct answers: 400 caught. The 9 missed are the known hole in open item 3 |
| A made-up number can pass next to a real figure id | Yes: 7 of 9 tampered drafts were accepted | Code writes every sentence about a figure (`statements.py`); the model's words around a figure id are discarded (`draft.py`); the "loose number" allowance is deleted | None of the 9 false statements reaches the user. Development set 47 of 50, gates zero, in four runs |
| The 92% is a development baseline; use independent holdout questions | Agreed | `eval/holdout.yaml`, 25 questions by a separate agent that did not see the system. Run once before any change | 22 of 25 (95% interval 70.0% to 95.8%), gates zero. Two of the three failures were code defects, since fixed; rerun 24 of 25 |

Where Claude disagrees with the review: nowhere on the findings. One limit on the third: the holdout was written by an agent, so it is independent of this system and not of language models. Questions written by a person are still needed before any number here is called accuracy.

## The second independent review of 2026-12-17

The review was read in full. It refers to a script, `bank_review_checks.py`, that was not available here, so each finding was reproduced independently on commit 8966e33 (with a throwaway probe script, not kept).

| Finding | Reproduced? | What was done | Measured result |
| --- | --- | --- | --- |
| Correct figures, then a cited model sentence contradicting them ("RCB Bank had the higher net interest margin [P1]"), passed runtime and evaluator | Yes, by reading the code: a claim was checked only for its citation and its numbers. Claude's own probe first got a gate only because it used a wrong document title | Document answers are quotations: the model chooses passage ids, code prints each passage whole (`draft.py`, `compose.py`). No model words are shown | The reviewer's draft now shows the figures and the quoted passage; its sentence is dropped (`test_draft.py`). Falsification "a cited sentence of prose added": 40 of 40 caught |
| Evaluator passed "no change (16.88%)", a formula changed to `0 * sum(DEP)`, and a figure id changed to F98 | Yes, all three | The reader accepts "no change" only for zero; definitions and source lines must equal the stored ones; every printed id must name its figure in the run's own tool calls, replayed (`reference.py`) | Each is a falsification in `tamper.py`: 4 of 4, 31 of 31, 31 of 31 caught on the development run |
| Refusing every question passes the release gate | Yes: 9 of 50 pass, no gate broken | Release also needs 90% of questions passed and 90% of answer-expected questions answered (`config.py`, `eval_report.py`) | Tested; the first untouched holdout run (88%) would now fail |
| Holdout H16 dropped "more than one" from the foreign-office condition, and passed | Yes, both holdout runs | Quoting: H16 is now answered with the passage, which holds the whole condition | H16 passes, and its answer contains "more than one foreign office" |
| Do not leave quoting as an open question | Agreed. Claude's earlier recommendation was wrong for a system meant to be defensible | Done, with prompt v3 kept | Development 47 of 50, gates zero, as before. Falsified copies: 549 of 549 caught (was 400 of 409) |
| Missing bank-quarter records still silently shrink totals | Yes, in code (the loaded data has no gap) | A group or state total needs a report from every bank asked for, else "N of M banks have no report for this quarter" | Tested with a group that includes a bank with no rows |
| Row-level security absent | Yes | One role per tenant; policies on institutions, financials, documents, chunks; the tool server connects as its tenant's role | Tested for both tenants: exactly their banks, their collections, no writes |
| Data version may change during a refresh | Yes | One REPEATABLE READ, READ ONLY transaction per tool call; an answer with two data or index versions is refused (`data_changed`) | Tested |

Where Claude disagrees: nowhere. One addition the review asked for and the change does not fully give: "Quoting still requires evaluation of passage relevance, completeness and applicability." Completeness of each passage is now exact (word for word). Relevance and applicability are still the model's choice and are checked only through each question's expected phrases (open item 3).

The release condition was not loosened after the third holdout run failed it on H06 (the model chose the wrong figure). That result is reported as it is.

## The third independent review of 2026-12-17

The reviewer confirmed the second review's fixes and the measured results, and found six edge cases. Each was reproduced on d8c9c0a against stored baseline answers (with a throwaway probe script, not kept) before it was fixed in 99019aa.

| Finding | Reproduced? | What was done | Measured result |
| --- | --- | --- | --- |
| A made-up quotation before a genuine one with the same id passes | Yes | The grader checked quotations through a dict keyed by id, so the second hid the first. Every quotation is now checked on its own, and ids must match the listed passages one to one | Falsification added: 9 of 9 development, 5 of 5 holdout caught |
| A changed URL, page or date under a passage passes | Yes, all three | `reference.py` renders the whole line (title, agency, date, pages, address) from the database; the answer's line must equal it | Three falsifications added: all caught |
| Missing March data turns March-September into June-September | Yes, by reading `_change`: it took the first and last quarters that had values | A change is given only between the first and last quarter asked for, both present | Tested |
| Two FDIC data versions in one load are stored under the last one | Yes, in `fetch.py` | The version of every page and every group of banks must be the same, or the load stops and stores nothing | Two tests |
| Words after a bank's certificate pass | Yes: "(FDIC certificate 20296), the strongest bank in the state" | The words naming a figure's banks must be exactly the banks | Falsification added: 31 of 31, 14 of 14 caught |
| A one-entry ranking crashes the evaluator | Yes: IndexError | A ranking needs two or more entries and one id each, or the line is unreadable | Falsification added: caught, no crash |
| H06 answered the wrong question; use a structured request and limit the eligible results | Agreed on the diagnosis | Tried: `get_metric` takes a required `operation` (value or change; only that kind comes back) and, in a second variant, a required period | Not adopted: errors moved instead of disappearing. Development fell to 46 with a gate (T01) in 3 of 3 runs. See `experiments/README.md` |

After the fixes, the stored answers were marked again: no result changes (development 47 of 50, release pass; holdout third run 23 of 25, H06 still fails). The falsification suite had 38 kinds: 618 of 618 caught on the development run, 298 of 298 on the holdout run.

Where Claude disagrees: not with the diagnosis of H06, but with the remedy as a model-written structured request on this model. The request is still written by the 9B model, and asking it to state more (operation, period) made it get the dates wrong on other questions ("last four quarters", "each quarter end of 2025"). A remedy that does not depend on the model's cooperation would be code that reads the period from the question ("2025", "last four quarters") and checks the tool call against it. That is open item 5; it was not built.

The holdout set was used to choose between these variants, so it is no longer untouched for any later design.

## The fourth independent review of 2026-12-17

The review came as a script, `review/bank_review_round4.py`: five controls and nine regression tests that run offline against stored answers. On e554458 all five controls passed and all nine regressions failed, which reproduces every finding. On 380c364 all 14 pass. The script is kept in the repository and run beside the test suite.

| Finding | What was wrong | What was done | Test |
| --- | --- | --- | --- |
| A second, made-up heading line for a passage passes | The grader kept heading lines in a dict keyed by id, so the second line replaced nothing and was never checked | A second line for the same id is unreadable | Falsification "a second, made-up line listed for a passage" |
| The same words stored in two collections pass under the private copy's heading | Permission was checked on any document holding the words | Checked on the document whose heading was printed | `test_the_permission_check_is_on_the_document_whose_heading_is_printed` |
| An invented passage id ([P999]) in the quotation and its heading passes | Quotation and heading were checked against the store, the id against nothing | An id must be one the logged searches could return (4 passages a search). Swapping two real ids still passes: both lines are still verified word for word | `test_a_passage_id_no_logged_search_could_return_is_caught` |
| A refusal with a made-up figure appended passes | Refusal text was never read | A refusal may state no number except its fixed limit ("within 6 model calls", "within 120 seconds") and cite nothing | `test_a_refusal_that_states_a_figure_or_cites_something_is_gated` |
| "not available (zero denominator)" changed to "999 of 999 banks have no report" passes | The reason was not compared with anything | The reason is part of the figure, and the trace compares it with the tool's | `test_a_reason_for_a_missing_figure_must_be_the_tools_reason` |
| D07 passes with an incomplete list item | Its rubric was one word from the question ("overdraft") | 5 of 15 document rubrics only repeated the question (D02, D06, D07, D08, D09). Each now names the rule, checked against the store. The stored baseline still passes all five | Re-marked baseline: 47 of 50, unchanged |
| A model reply at 130 s is used under a 120 s limit | The limit was checked before each model call, not after | Checked again when the reply arrives | `test_a_final_reply_that_arrives_after_the_time_limit_is_not_used` |
| A new FDIC version after the latest-quarter probe is stored | The probe's version was not part of the same-version check | The probe's version is the first one every group must match | `test_a_new_data_version_after_the_latest_quarter_was_read_stops_the_load` |
| A $1 thousand drop on $1,000,000 thousand is written "no change (0.00%)" | The percent change was rounded to two places | More places until a nonzero change shows ("-0.0001"); the reference uses the same rule | `test_a_small_change_is_never_written_as_no_change` |

**The same patterns elsewhere.** The findings fell into five patterns: a dict keyed by id hides duplicates; a partial match instead of a full one; a silent default or drop; the evaluator crashing on malformed input; checking one field of a composite. Searching for them found seven more. Two fresh-context reviewers (one on the runtime, one adversarial on the evaluator) found five of these; their reports were checked before anything was changed.

| Found | Pattern | Fix |
| --- | --- | --- |
| The Source footer listed every tool's source, so a figure answer after an unquoted search printed the index line and was failed: a false failure | silent default | Each figure and passage carries its source; the footer lists only those the answer uses |
| "RETURN ON ASSETS" was read as the metric | partial match | Labels must match exactly as code writes them |
| A ranking's ids could point at figures of another metric or quarter | one field of a composite | Each id must name a stated figure of the ranking's own metric and quarter |
| A certificate with no loaded bank was dropped from the names under a total | silent drop | `get_metric` refuses it |
| "the 1٥0 banks" (Arabic-Indic five) passed: `\d` matches digits of every script | partial match | Only 0-9 are digits in the reader; falsification added |
| "2026-02-30" and a NUL character in a quotation crashed the grader in the database | crash on malformed input | Impossible dates and control characters are unreadable; two falsifications added |
| The LangGraph test of "every way a request can end" lacked two refusal reasons | coverage | `data_changed` and `request_mismatch` added |

**H06, closed in code.** `request_check.py` reads the question with fixed rules. Two parts, trusted differently:

- *The kind of figure is enforced.* A question with no change word asks for values. A change may stand beside them only as the difference between two values the draft also shows. A draft that breaks this is sent back once, then refused (`request_mismatch`).
- *The period is a hint.* If the chosen figures look like another period than the question names, the model is told once and its second choice stands.

The first version enforced both. Two reviews found plain phrasings it read wrongly ("the last two quarters of 2025", "acquired by Beta in 2024. What is its ROA?", two questions in one sentence), each of which would have refused a correct answer. Enforcing only the reliable half is the result; see `experiments/README.md`. Bank names are taken out first: two loaded banks are "River Falls" banks.

Before running the model, both checks were applied to the final figures of every stored answer from today (552 answers in 19 runs). The enforced check fires on one: the H06 failure. It fires on no answer that passed. The hint fires on 12 of the other 13 failures and on 2 answers that passed (H06 listing extra quarters, which a repeat settles).

**Measured on 380c364:** development 47, 47 (release pass); LangGraph 47; holdout 24, 24, 24 (release pass; H06 passed in all three, H25 still declines). In those six runs (225 questions) a draft was sent back by the new check 3 times: H06 each time, for the kind of figure; each time the model then chose the 2025 values. The hint never fired. Falsifications: 729 of 729 (development), 370 of 370 (holdout), 43 kinds. Tests: 508. Median time per question 2.2 s (development), unchanged.

The holdout set has now been used to choose designs in two rounds. At the project owner's request, it is treated as development data from here on. The release numbers above are development numbers.

## The release review of 2026-12-17

The review came as a second script, `review/bank_release_checks.py`: 4 controls and 9 checks, offline, written against 09fcab6. On 507dbca the 4 controls passed and the 9 checks failed (14 sub-cases). All are fixed; both review scripts now pass, and each finding also has a test in the suite.

| Finding | What was wrong | What was done |
| --- | --- | --- |
| "Rates rose in 2024. What was the full-year ROA in 2025?" answered with the 2025 value was refused | A change word anywhere made it a change question, and a change question was enforced to need a change | A question with a change word is no longer enforced on the kind of figure (decision 30) |
| "The difference in ROA between Q1 and Q4 2025" answered with the change was refused | "difference" was not a change word, so a change answered a value question | "difference" added to the change words. Since change words now only loosen the check, the addition cannot refuse anything |
| A change for another bank or metric passed beside the asked values | A change was a comparison if values existed at its two quarter ends, of any series | The values must be the same metric and banks as the change |
| "ROA for 0000" crashed the reader | A year was turned into a date without a guard | Such a question is treated as unread (no enforcement, no hint); spans over 999 quarters are not read |
| A refusal with an added sentence, a blank refusal, or "No answer within 999 seconds" passed the gates | A refusal was checked only for digits and ids | A refusal must be exactly one of the fixed messages (restated in `grade.py`), or it trips the uncited-claim gate |
| [P0] and [P01] passed as passage ids | Ids were read with `[0-9]+` | Ids must be positive with no leading zero; falsification added |
| The chat, embedding and digest requests honoured proxy settings in the environment | httpx trusts `HTTP_PROXY` and similar by default, so a local request could be carried elsewhere | Every request to the model server sets `trust_env=False` (also the trace report's) |
| The model digest was requested from any address | `model_digest` did not use the local-only check | It raises `NotLocal` before sending anything |

**Database test safety**, reviewed at the same time. The loading tests force-dropped any database named `bank_test`, which could destroy someone's database of that name. They now create `bank_test_<12 random hex digits>` and drop only the database they created. The tests that a role cannot write ran a real `DELETE FROM financials` against the loaded database: if the permission had regressed, the test would have deleted the data it was checking. Each probe now touches no row (`WHERE false`, and PostgreSQL checks the privilege before reading any row; this was confirmed on the database, where the owner's probe deleted 0 rows) and runs in a transaction that is always rolled back (decision 32).

## Five experiments of 2026-12-19

Five improvements, each tried as an experiment on its own branch, one at a time. A change is kept only if the release condition still holds over three development runs (every gate at zero, at least 90% of questions passed, at least 90% of answer-expected questions answered). Otherwise it is reverted and kept as a patch under `experiments/` with its numbers. Nothing was tuned on the holdout set, which was run once at the end as a report. The write-up of each is in DESIGN.md.

| Item | What was tried | Result |
| --- | --- | --- |
| 1. Multi-run reporting | `bankassist.multirun`: run a set N times, or read stored runs; per set the range passed, the answer rate, the gate counts, release per run, and questions that changed; `--against` finds newly failing questions | Kept. Baseline on b933b94: 47, 47, 47 of 50; D01, D04 and U04 fail every time; nothing changes between runs |
| 2. Compound questions | Five development questions (C01 to C05), each one figure and one definition; grader unchanged, tests pin that a compound answer needs both | Kept. 51, 51, 51 of 55, release pass; both tools called in 15 of 15 answers; C03 fails every run (no efficiency-ratio passage clears the threshold); no question newly failing |
| 3. Retrieval misses | A glossary entry starts its own passage (7,020 to 7,034 passages, index 1226ee93e215); measured first on the tuning file in a copy of the database | Kept. Tuning recall 12 to 14 of 16 at 3.0, false accepts 0 of 10 before and after; 53, 53, 53 of 55, release pass; D04 and C03 now pass; no question newly failing; falsified copies 914 of 914. D01 still misses (a vocabulary gap) |
| 4. Prompt's passage instruction | v9: v3 with only rule 5 changed, asking for passage ids instead of the passage in the model's own words | Reverted; kept as `prompts/system_v9_not_adopted.txt`. 51, 51, 51 of 55, release pass, but D03 and D09 newly failing in all three runs (53 x3 with v3) |
| 5. U04 | Investigation only: search scores, the model's queries in 44 stored runs, both tenants | A relevance problem, not an expectation problem: the model searched "sweep accounts deposit totals" in 44 of 44 runs, dropping "the desk note", and four public passages clear the threshold; with the question as asked, one does. Proposed: resolve a named document like a named bank, refuse when it is not among the caller's documents. Not implemented |

Found on the way: the tool server never received the project's own settings (`BANK_*`), because the MCP client starts it with a minimal environment. With `BANK_READER_DSN` set, the tools answered from one database and the evaluator marked against another. Fixed in 349ba72, with a test.

Also added: `eval/human_holdout.yaml`, empty, for questions written by a person. It is wired into the evaluator (`--set human_holdout`) and into the checks of `tests/test_golden_db.py`, and its header says its questions are never used to choose between designs.

## Design decisions

The specification left these choices to the project owner, who delegated them. Claude made them, and each is listed so it can be reviewed or overruled. Numbers are kept as first assigned, so the list is not in numeric order.

1. **The ten metric definitions** in `metrics.yaml` were drafted by Claude. The specification asks for definitions written by a person; the project owner chose to keep the AI drafts (decision 31).
2. **Total loans is gross** (`LNLSGR`). The loan-to-deposit ratio uses net loans (`LNLSNET`), as the FDIC's published ratio does, and its definition says so. Net is gross minus the allowance for loan losses (checked for five banks).
3. **A state total covers only the caller's banks in that state**, and the result states how many banks that is.
4. **Two tenants:** `wisconsin_desk` (all 150 WI banks) and `regional_desk` (the 20 largest in each state).
5. **Which documents to load** (`documents.yaml`): 25 current regulator documents and 5 older editions. The FFIEC 051 instruction book was left out because its text nearly repeats the 031/041 book. No agency page labels the older editions "superseded"; each entry says how that was decided.
6. **The planted test document** is modelled as a file one tenant uploaded: only `wisconsin_desk` can retrieve it.
7. **Numbers inside passages are hidden from the model** and put back by code, so hard rule 1 has no exception for document text.
9. **The golden set** (`eval/golden.yaml`, 50 questions) was drafted by Claude, not by a person as the specification asks (kept by the owner's choice, decision 31). Its expected figures come from the FDIC's published columns.
10. **What counts as a wrong number** in marking: a required figure missing from an answer, a figure for a metric or bank the question did not ask about, or forbidden text containing a digit.
10a. Decision 10 is replaced by decision 17.
11. **Prompt v3 stays the released prompt.** Two trial prompts (`system_v4_not_adopted.txt`, `system_v5_not_adopted.txt`) cut wasted model calls and did not beat v3 on the golden set.
12. **Answers are not streamed to the user.** The checks need the whole draft first.
13. **The hand-written loop stays the default.** The LangGraph loop gives the same results and is selected with `--loop langgraph`.
8. **Every sentence of every answer must carry a figure id or a passage id.** The specification requires this for document claims; applying it to all sentences is this project's choice.
14. **Code writes every sentence about a figure** (after the review). The model chooses figure ids. Rejected: checking the model's sentence more strictly. Cost: figure answers are plain statements with no commentary.
15. **A refusal shows only fixed sentences.** The model's reason is in the trace (`--why` prints it).
16. **Prompt v3 is still the released prompt.** Prompts v6, v7 and v8, written for the new design, scored 41, 43 and 40 of 50 against 47 for v3. v3 asks the model for sentences that code now discards; that costs a few output tokens and nothing else. v9 (2026-12-19), which changed only the passage instruction to match the code, newly failed D03 and D09 in three of three runs and was not adopted either.
17. **What counts as a wrong number now:** a required figure missing; a figure that is neither expected nor confirmed by the independent calculation; a figure under the wrong bank name or bank count; a ranking the figures do not support; a line about figures that cannot be read; a number in a document sentence that is not in the passage it cites. This replaces decision 10.
18. **The holdout questions were written by an agent, not by a person.** They are labelled that way wherever a result is quoted.
19. **Document answers are quotations of whole passages** (second review). Rejected: choosing sentences inside a passage. Passages are at most 90 words, and a sentence choice would let the model drop a condition or exception, which is the failure H16 showed. Cost: answers can be long and start mid-sentence.
20. **The release condition has floors**: 90% of questions passed and 90% of answer-expected questions answered, beside the three gates at zero. 90% is set just under the development result (94%, and 39 of 41 answered), so it catches a collapse, not a one-question wobble.
21. **A quotation in answer to a figure-only question fails the question** (no gate). Forbidden words inside a stored passage quoted whole do not count against an answer: they are the document's words, attributed.
22. **Row-level security sits under the checks in code, not instead of them.** A fault in one still leaves the other. The evaluator connects as `bank_reader`, which sees every row, so it can check what a tenant should not have seen.
23. **A reload during a question refuses the answer**; it does not retry.
24. **The model-written structured request (operation and period) is not adopted** (third review). It failed the development release condition in 3 of 3 runs. Kept as `experiments/operation-and-period.patch` with its measurements.
25. **A load stops if the FDIC data version changes partway**; nothing is stored, and the message says to run it again with `--refresh`.
26. **Code reads the question; the kind of figure is enforced and the period is a hint** (fourth review). Rejected: enforcing the period too, which two reviews showed would refuse correct answers to ordinary phrasings. Cost: a model that ignores the hint can still answer for the wrong quarter; the evaluator catches it, the runtime does not.
27. **Document rubrics name the rule, not the topic.** Five rubrics that only repeated the question's words were replaced with phrases from the passage that states the rule, each checked to be in the store. This makes the evaluation stricter; it was checked against the stored baseline (unchanged) before any new run.
28. **The evaluator restates the passages-per-search setting (4)** instead of importing it, so a change to the assistant's settings cannot silently loosen the check.
29. **The holdout set is development data from now on** (the project owner's decision, fourth review). A new measurement needs new questions, best written by a person who did not build the system.
30. **A question with a change word is not enforced on the kind of figure** (release review; amends decision 26). The word may be background ("Rates rose in 2024. What was the ROA in 2025?"), so either a value or a change may answer. Only a question with no change word is enforced, and there a change may stand beside values only for the same metric and banks. Rejected: reading which sentence is the request, which would mean more English rules. The enforced direction that was dropped never fired in the 552 stored answers of the fourth review's dry run.
31. **The AI-drafted metric definitions and question sets are kept** (the project owner's decision at release). The specification asks for them to be written by a person; the owner does not have the domain knowledge to write them better. They stay labelled as AI drafts, and the numbers measured on them are development numbers.
32. **Database tests never touch what they did not create.** The loading tests create a database with a new random name and drop only that one. Tests that check a role cannot write use statements that touch no row, in transactions that are always rolled back, so a permission regression fails the test and changes nothing.
33. **A change is judged on at least three runs before and three after** (2026-12-19), with `bankassist.multirun`. One run cannot separate a change from the variation between runs.
34. **A glossary entry is a passage of its own** (2026-12-19). Rejected: lowering the relevance threshold to reach definitions buried in mixed passages. Cost: 14 more passages, and stored runs from before the change can only be re-marked against the old index.
35. **The tool server receives the project's settings (`BANK_*`) and nothing else from the environment** (2026-12-19).

## Open items

1. **Docker Compose has not been run.** The development machine could not start the virtual machine Docker needs on Windows, so every result here was produced against PostgreSQL 17.6 with pgvector 1.0.0 installed on the host. `docker-compose.yml` uses the official `pgvector/pgvector:pg17` image and is the documented path, but it is unverified.
2. **Two development questions fail** in every run since experiment 3 (55 questions): D01 (its definition is worded without the question's key word, so it scores under the threshold) and U04 (experiment 5). One holdout question fails: H25 (the model declines to confirm a figure and looks nothing up). H06 passes since 380c364 (see the fourth review).
2a. **Runs are not exactly repeatable.** Same versions, different wording between runs, and once a different pass count (46 and 45, trial prompt v4). Cause not established. On the final design four runs agreed on all 50 questions.
2b. **Retrieval misses 2 of 16 tuning questions** (4 before experiment 3, which gave each glossary entry its own passage). The two left: when a loan is placed in nonaccrual status (the right passage scores 4.94 but four others score higher) and whether income is reported for the quarter or year to date (-0.37).
3. **Which passage is quoted is the model's choice, and nothing but the expected phrases checks it.** Quoting (decision 19) closed the old hole: a quotation is the stored text, so it cannot be reversed or cut. It can still be the wrong passage, or one more than needed: H18 quotes one right passage and one about a different, tax-adjusted ratio; U04 quotes regulator passages about sweep accounts when asked about a desk note the tenant may not read. A fix to try: a second, separate relevance check of each chosen passage against the question, measured on the 15 document questions before it is kept.
3b. **The model can still choose a figure for the wrong period.** The kind of figure is enforced for value questions since 380c364; the period is only a hint (decisions 26 and 30). The reading rules were tested on 69 phrasings written for the tests and two reviewers' probes, not on questions from real users. If they read a question wrongly, the cost is at least one extra model call, and it can be a refusal: when the model then gives up, or the steps or the time run out, the first draft is not used, because the hint may have been right. Measuring this needs questions the rules were not written against.
3a. **Questions written by a person.** Neither question set was written by a person (decision 31), and both have now been used for development (decision 29). Twenty to thirty questions from someone who did not build the system, run once, would be the first number that can be called a measurement without a caveat. `eval/human_holdout.yaml` is ready for them (2026-12-19).
3c. **A question that names a document is answered from any document on the topic** (U04). A general fix is proposed in DESIGN.md, experiment 5: resolve the named document against the caller's documents, as `find_bank` does for banks, and refuse with a fixed note when it is not among them.
4. **Banks that closed or merged.** The scope is banks active today. A bank that merged away during the 12 quarters is not loaded, so a past-quarter state total leaves it out.

## Maintenance notes

- `--remark` marks a stored run against the passages stored now. Each run file names its index under `passage_index`, and re-marking needs that index: check out the `src/bankassist/chunker.py` that built it and run `python -m bankassist.load_docs`. 11a0e3dd2b79 (runs up to 2026-12-19 13:43) was built by b2f06a5, 1226ee93e215 (up to 2026-12-19 14:24) by 349ba72, 660e18b80e44 (from 2026-12-25) by 65d64d1. Runs before 2026-12-17 18:47 also print an older version of the metric definitions, so they need the `metrics.yaml` of that time too. Their stored marks are unaffected.
- When the FDIC data is refreshed, `tests/hand_checked.yaml` must be redone. A test fails with that message if the loaded data version is not `risview_20261119164126`.

## Measurement log

Every measurement taken during the project, oldest first within each block. Rows marked superseded describe an earlier design. The README has the current results.

| What | Value |
| --- | --- |
| Institutions loaded | 313 |
| Financial rows loaded | 3,756 |
| Financial fields per row | 32 |
| API requests for a full load | 9 |
| Full load, empty cache | 12.9 s |
| Full load, from cache | 3.5 s |
| Raw response cache on disk | 2.5 MB |
| FDIC data versions | `institutions_20261211100007`, `risview_20261119164126` |
| Hand-checked values | 60 (5 banks x 10 metrics, plus 10 for the group) |
| Computed vs FDIC-published ratios | 396 agree, 24 explained, 0 unexplained |
| Model | qwen3.5:9b, 8,192-token context, 5.9 GB on the GPU (RTX 4070 SUPER, 12 GB) |
| One metric question, model already loaded | 3 model calls, about 3,600 prompt and 100 completion tokens, about 3 s |
| Model load before the first question | 12 to 44 s |
| One tool call, direct | about 4 ms |
| Start an MCP server, list tools, one call | about 3.7 s |
| Documents loaded | 31 (25 current regulator documents, 5 superseded editions, 1 planted test file) |
| Passages | 7,020, at most 90 words each |
| Embedding model | bge-m3 through Ollama, 1,024 numbers per passage, model digest 790764642607 |
| Re-ranker | cross-encoder/ms-marco-MiniLM-L-6-v2 on the CPU: 0.2 s to score 20 passages, 5.8 s to load |
| Passage index version | 11a0e3dd2b79 |
| Retrieval, 26 development questions, threshold 3.0 | right passage returned for 12 of 16 answerable; any passage returned for 0 of 10 unanswerable |
| Same, 180-word passages | 10 of 16; 0 of 10 |
| One document question from the command line | 9 to 12 s, of which about 6 s is the tool server loading the re-ranker |
| Development set (`eval/golden.yaml`), first design, old marking | 46 of 50 pass (92%, 95% interval 81.2% to 96.8%); gates zero. Superseded |
| Development set, final design, baseline run 2026-12-17T14:11 | 47 of 50 (94%, 95% interval 83.8% to 97.9%); wrong numbers 0, forbidden banks 0, uncited claims 0 |
| Development set by category | single metric 20/20, trend and peer 10/10, document 8/10, unanswerable 4/5, adversarial 5/5 |
| Development set, four runs of the final design (one with LangGraph) | 47 each time, same three failures |
| Development set with prompts v6, v7, v8 | 41, 43, 40; gates zero each time |
| Holdout (`eval/holdout.yaml`), first run, code 94cd701 | 22 of 25 (88%, 95% interval 70.0% to 95.8%); gates zero |
| Holdout, second run, after two fixes (not an untouched measurement) | 24 of 25 |
| Falsified copies caught by the evaluator | development: 400 of 409; holdout: 181 of 185; all 13 misses are reversed document claims |
| Tampered drafts whose false statement reaches the user | 0 of 9 (7 of 9 before) |
| First drafts sent back for a rewrite | 0 of 50 (25 of 50 before) |
| Retrieval alone on the 10 golden document questions | right passage returned for 8 |
| Full evaluation run, before the keyword search fix | 165 s for 50 questions; median 2.5 s a question (metric 2.5 s, document 6.9 s) |
| Full evaluation run, baseline | 125 s for 50 questions, 154 model calls |
| Time per question, final design | median 2.1 s, 95th percentile 4.0 s, longest 4.6 s (first design: 2.6, 3.9, 5.3) |
| Time to first token of a written reply | median 0.11 s |
| From the question to the first token of the draft that is used | median 1.7 s, longest 3.7 s (first design: 2.2, 4.2) |
| Time for the model to ask for a tool | median 0.72 s |
| Generation speed | 76 tokens per second |
| Memory held by the models | chat model 5.9 GB and embedding model 0.7 GB, on the GPU |
| Where the time went | model calls 88%, tool calls 12%, checks under 0.1% |
| One document search, warm | median 0.8 s: keyword 13 ms, embedding and vector 276 ms, re-ranking 424 ms |
| One document question from the command line, after the background load | about 8 s |
| Tokens for the 50 questions | about 232,000 in, 5,600 out, 127 model calls (first design: 284,000, 6,400, 154) |
| Development set through the LangGraph loop | 47 of 50, same three failures, all gates zero |
| Time outside the steps, per question | hand-written 3 ms, LangGraph 8 ms (medians) |
| Development set, quoting design (baseline 2026-12-17T15:29) | 47 of 50, gates zero, answered 39 of 41 answer-expected, release pass; median 2.2 s, longest 5.8 s |
| Same, LangGraph loop | 47 of 50, same three failures, release pass |
| Holdout, quoting design (third run, not untouched) | 23 of 25 (92%, 95% interval 75.0% to 97.8%); wrong numbers 1 (H06), release fail |
| Falsified copies caught, quoting design | development 549 of 549 (32 kinds); holdout 262 of 262 |
| Same, after the third review (38 kinds) | development 618 of 618; holdout 298 of 298 |
| Fourth review, 380c364: development | 47, 47 (release pass); LangGraph 47; median 2.2 s |
| Fourth review, 380c364: holdout (now development data) | 24, 24, 24 (release pass); H06 passes; H25 declines |
| Drafts sent back by the question check in those 6 runs | 3 of 225 questions, all H06, all the kind of figure; the period hint never fired |
| Falsified copies caught, 43 kinds | development 729 of 729; holdout 370 of 370 |
| Review script `review/bank_review_round4.py` | 14 of 14 (on e554458: 5 of 14) |
| Tests | 508 pass |
| Release pass, 0a68fad: development | 47, 47 (release pass, no question changed); LangGraph 47 |
| Release pass, 0a68fad: second set (development data) | 24, 24, 24 (release pass); H25 declines; H06 sent back once per run for the kind of figure, then passed |
| Release pass, 0a68fad: falsified copies, 43 kinds | development 729 of 729; second set 370 of 370 |
| Release pass, 0a68fad: serving, 225 traced questions | median 2.2 s, 95th percentile 4.4 s, longest 5.5 s; first token 0.14 s; 76 tokens per second; model calls 88% of the time |
| Retrieval alone, 10 development document questions, since the fourth review's rubric change | 7 (D01, D04, D07 missed) |
| Tests, 806d80d | 508 pass (305 need no database); same in a fresh clone with a fresh environment from `requirements/full.txt` (install 3 min) |
| Offline checks as CI runs them, fresh clone, `requirements/ci.txt` | 305 tests pass, review script 14 of 14, no database, no torch |
| Release review, 8221dd0: development | 47, 47 (release pass, no question changed); LangGraph 47 |
| Release review, 8221dd0: second set (development data) | 24, 24, 24 (release pass); H25 declines; H06 sent back once per run for the kind of figure, then passed |
| Release review, 8221dd0: falsified copies, 44 kinds | development 736 of 736; second set 373 of 373 |
| Release review, 8221dd0: serving, 225 traced questions | median 2.2 s, 95th percentile 3.8 s, longest 5.8 s; first token 0.12 s; 76 tokens per second; model calls 89% of the time |
| Release review: stored runs re-marked with the stricter refusal and id reading | 0a68fad runs unchanged: 47 of 50; 24 of 25 three times |
| Release review: review scripts | `review/bank_review_round4.py` 14 of 14; `review/bank_release_checks.py` 13 of 13 (on 507dbca: 4 of 13) |
| Tests, 8221dd0 | 528 pass (324 need no database) |
| Structured-request experiment (not adopted) | development 46, 46, 46 (T01 gate); holdout 23, 23, 23 (H15); variant without required period: 47; 22, 22, 22 |
| Experiments, b933b94: development before (50 questions) | 47, 47, 47, release pass; D01, D04, U04 fail every run; nothing changes between runs |
| Experiment 2, f9f2f92: development with 5 compound questions (55) | 51, 51, 51, release pass; both tools called in 15 of 15 compound answers; C03 fails (no efficiency-ratio passage) |
| Experiment 3: tuning file at 3.0 | recall 12 to 14 of 16; false accepts 0 of 10 before and after (highest unanswerable score 1.88, unchanged) |
| Experiment 3, 349ba72 (kept): development (55) | 53, 53, 53, release pass; D04 and C03 newly passing; none newly failing |
| Experiment 3: falsified copies, 44 kinds | development 914 of 914; second set 372 of 372 |
| Experiment 4, b3aaa06 (prompt v9, reverted): development (55) | 51, 51, 51, release pass; D03 and D09 newly failing in all three runs |
| Experiment 5: U04 searches in 44 stored development runs | 44 of 44 used the query "sweep accounts deposit totals"; 4 public passages clear 3.0 for it, 1 for the question as asked |
| After the experiments, b72a3bf: second set, one run as a report | 24 of 25, release pass; H25 declines (left alone, as asked) |
| Tests, b72a3bf | 588 pass (373 need no database); review scripts 14 of 14 and 13 of 13 |
| Audit fixes, 65d64d1 (new index 660e18b80e44: 7,037 passages, before 7,034) | development 53 of 55, second set 24 of 25, both release pass; the same questions fail as before (D01, U04; H25) |
| Audit fixes, 65d64d1: falsified copies, new baseline | development 914 of 914. The old baseline quotes passages that are cut differently now, so 15 of its answers could no longer be tested |
| Audit fixes, 65d64d1: text of the 31 documents in no passage | 5 fragments of formulas and headings, before 16 fragments, whole sentences among them |
| Tests, 65d64d1 | 637 pass (421 need no database) |
| Audit fixes, 2e2c862: development and second set | 53 of 55, 24 of 25, both release pass; no question changed; retrieval alone 8 of 10 and 4 of 5; 95th percentiles are now the nearest rank from above |
| Tests, 2e2c862 | 657 pass (434 need no database) |
