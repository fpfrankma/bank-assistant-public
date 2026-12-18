# Plan

The full brief, including the hard rules and how to work with the owner, is in [BRIEF.md](BRIEF.md).
One stage at a time. Each stage ends with a stop, and the next starts only when the owner says so.

**All eight stages are finished (2026-12-17), and the findings of all four independent reviews of 2026-12-17 are answered** (sections below). The owner said on 2026-12-17 to continue autonomously, so the stop after each stage was lifted. What is left is the owner's: read the decisions below, rewrite the metric definitions, write their own questions, and get Docker running. The quote-or-paraphrase question (old open item 3) was settled by the second review: document answers are quotations.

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

## The independent review of 2026-12-17: what was found and what was done

Only the review's three findings, as the owner summarised them, reached Claude; the full text did not. If it says more, it has not been answered.

| Finding | Reproduced? | What was done | Measured result |
| --- | --- | --- | --- |
| The evaluator passed an answer with its conclusion reversed | Yes: 5 of 5 falsified copies of one answer passed | The evaluator reads the answer text (`answer_reader.py`, `grade.py`, `reference.py`). `tamper.py` falsifies correct answers to test it | 409 false copies of 40 correct answers: 400 caught. The 9 missed are the known hole in open item 3 |
| A made-up number can pass next to a real figure id | Yes: 7 of 9 tampered drafts were accepted | Code writes every sentence about a figure (`statements.py`); the model's words around a figure id are discarded (`draft.py`); the "loose number" allowance is deleted | None of the 9 false statements reaches the user. Development set 47 of 50, gates zero, in four runs |
| The 92% is a development baseline; use independent holdout questions | Agreed | `eval/holdout.yaml`, 25 questions by a separate agent that did not see the system. Run once before any change | 22 of 25 (95% interval 70.0% to 95.8%), gates zero. Two of the three failures were code defects, since fixed; rerun 24 of 25 |

Where Claude disagrees with the review: nowhere on the findings. One limit on the third: the holdout was written by an agent, so it is independent of this system and not of language models. The owner's own questions are still needed before any number here is called accuracy.

## The second independent review of 2026-12-17

The review was read in full. It refers to a script, `bank_review_checks.py`, that was not available here, so each finding was reproduced independently on commit 8966e33 (`scratchpad/probe2.py`, not kept in the repository).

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

The reviewer confirmed the second review's fixes and the measured results, and found six edge cases. Each was reproduced on d8c9c0a against stored baseline answers (`scratchpad/probe3.py`, not kept) before it was fixed in 99019aa.

| Finding | Reproduced? | What was done | Measured result |
| --- | --- | --- | --- |
| A made-up quotation before a genuine one with the same id passes | Yes | The grader checked quotations through a dict keyed by id, so the second hid the first. Every quotation is now checked on its own, and ids must match the listed passages one to one | Falsification added: 9 of 9 development, 5 of 5 holdout caught |
| A changed URL, page or date under a passage passes | Yes, all three | `reference.py` renders the whole line (title, agency, date, pages, address) from the database; the answer's line must equal it | Three falsifications added: all caught |
| Missing March data turns March-September into June-September | Yes, by reading `_change`: it took the first and last quarters that had values | A change is given only between the first and last quarter asked for, both present | Tested |
| Two FDIC data versions in one load are stored under the last one | Yes, in `fetch.py` | The version of every page and every group of banks must be the same, or the load stops and stores nothing | Two tests |
| Words after a bank's certificate pass | Yes: "(FDIC certificate 20296), the strongest bank in the state" | The words naming a figure's banks must be exactly the banks | Falsification added: 31 of 31, 14 of 14 caught |
| A one-entry ranking crashes the evaluator | Yes: IndexError | A ranking needs two or more entries and one id each, or the line is unreadable | Falsification added: caught, no crash |
| H06 answered the wrong question; use a structured request and limit the eligible results | Agreed on the diagnosis | Tried: `get_metric` takes a required `operation` (value or change; only that kind comes back) and, in a second variant, a required period | Not adopted: errors moved instead of disappearing. Development fell to 46 with a gate (T01) in 3 of 3 runs. See `experiments/README.md` |

After the fixes, the stored answers were marked again: no result changes (development 47 of 50, release pass; holdout third run 23 of 25, H06 still fails). The falsification suite has 38 kinds: 618 of 618 caught on the development run, 298 of 298 on the holdout run.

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

**Measured on 380c364:** development 47, 47 (release pass); LangGraph 47; holdout 24, 24, 24 (release pass; H06 passed in all three, H25 still declines). In those six runs (225 questions) a draft was sent back by the new check 3 times: H06 each time, for the kind of figure; each time the model then chose the 2025 values. The hint never fired. Falsifications: 729 of 729 (development), 370 of 370 (holdout), 41 ways. Tests: 508. Median time per question 2.2 s (development), unchanged.

The holdout set has now been used to choose designs in two rounds. As the owner asked, it is treated as development data from here on. The release numbers above are development numbers.

## Decisions Claude made on 2026-12-17, at the owner's request

The owner delegated these. They were the owner's to make under the brief, so each is listed here to be reviewed or overruled.

1. **The ten metric definitions** in `metrics.yaml` were drafted by Claude. The owner should rewrite them in their own words.
2. **Total loans is gross** (`LNLSGR`). The loan-to-deposit ratio uses net loans (`LNLSNET`), as the FDIC's published ratio does, and its definition says so. Net is gross minus the allowance for loan losses (checked for five banks).
3. **A state total covers only the caller's banks in that state**, and the result states how many banks that is.
4. **Two tenants:** `wisconsin_desk` (all 150 WI banks) and `regional_desk` (the 20 largest in each state).
5. **Which documents to load** (`documents.yaml`): 25 current regulator documents and 5 older editions. The FFIEC 051 instruction book was left out because its text nearly repeats the 031/041 book. No agency page labels the older editions "superseded"; each entry says how that was decided.
6. **The planted test document** is modelled as a file one tenant uploaded: only `wisconsin_desk` can retrieve it.
7. **Numbers inside passages are hidden from the model** and put back by code, so hard rule 1 has no exception for document text.
9. **The golden set** (`eval/golden.yaml`, 50 questions) was drafted by Claude. The owner should read every entry and replace what they would ask differently. Its expected figures come from the FDIC's published columns.
10. **What counts as a wrong number** in marking: a required figure missing from an answer, a figure for a metric or bank the question did not ask about, or forbidden text containing a digit.
10a. Decision 10 is replaced by decision 17.
11. **Prompt v3 stays the released prompt.** Two trial prompts (`system_v4_not_adopted.txt`, `system_v5_not_adopted.txt`) cut wasted model calls and did not beat v3 on the golden set.
12. **Answers are not streamed to the user.** The checks need the whole draft first.
13. **The hand-written loop stays the default.** The LangGraph loop gives the same results and is selected with `--loop langgraph`.
8. **Every sentence of every answer must carry a figure id or a passage id.** The brief requires this for document claims; applying it to all sentences is this project's choice.
14. **Code writes every sentence about a figure** (after the review). The model chooses figure ids. Rejected: checking the model's sentence more strictly. Cost: figure answers are plain statements with no commentary.
15. **A refusal shows only fixed sentences.** The model's reason is in the trace (`--why` prints it).
16. **Prompt v3 is still the released prompt.** Prompts v6, v7 and v8, written for the new design, scored 41, 43 and 40 of 50 against 47 for v3. v3 asks the model for sentences that code now discards; that costs a few output tokens and nothing else.
17. **What counts as a wrong number now:** a required figure missing; a figure that is neither expected nor confirmed by the independent calculation; a figure under the wrong bank name or bank count; a ranking the figures do not support; a line about figures that cannot be read; a number in a document sentence that is not in the passage it cites. This replaces decision 10.
18. **The holdout questions were written by an agent, not by the owner.** They are labelled that way wherever a result is quoted.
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
29. **The holdout set is development data from now on** (the owner, fourth review). A new measurement needs new questions, best written by the owner.

## Stage 8: what is done

- `agent_steps.py` (the steps, moved out of `agent.py` unchanged), `agent.py` (hand-written routing), `graph_agent.py` (LangGraph routing).
- Both loops: 46 of 50 on the golden set with the same four failures, all gates zero. Thirteen scripted scenarios give identical results and conversations.
- LangGraph is a development dependency only (`pip install -e ".[dev]"`).
- 269 tests pass.

## Stage 7: what is done

- `trace.py`, `trace_report.py`, streamed model calls in `llm.py`, timings inside tools, the code version in `versions.py`.
- `python -m bankassist.trace_report` prints the serving numbers from the day's traces and explains the slowest request.
- A trace found the keyword search taking 7 s on some questions. Fixed: same results, 2.8 s instead of 264 s over 158 test queries.
- The re-ranker loads in the background when the tool server starts. A document question from the command line went from about 16 s to about 8 s.
- The evaluation runs are in `eval/runs/`. The baseline is now the run of 2026-12-17 13:15 (prompt v3, hand-written loop, code `c2c527e`): 46 of 50, all gates zero.
- 254 tests pass.

## Stage 6: what is done

- `eval/golden.yaml`, `grade.py`, `eval_report.py`, `evaluate.py`, `versions.py`, `session.py`, `prompts/system_v3.txt`.
- One command, `python -m bankassist.evaluate`, runs the 50 questions and prints the report against `eval/baseline.json`. It exits with 1 if any hard gate is not zero.
- Run 1 failed the gate (1 wrong number, 44 of 50). After two general fixes, run 2 passed it (46 of 50, 95% interval 81.2% to 96.8%). Run 3, with nothing changed, gave the same result on every question. Run 2 is the baseline. All three are in `eval/runs/`.
- `get_metric` now takes `start_quarter` and `end_quarter`, and refuses quarter ends outside the loaded range.
- 248 tests pass.

## Stage 5: what is done

- `documents.yaml`, `doc_fetch.py`, `doc_text.py`, `chunker.py`, `embed.py`, `load_docs.py`, `retrieval.py`, `rerank.py`, `citation_check.py`, `retrieval_report.py`, `local_only.py`, `prompts/system_v2.txt`, and the `search_guidance` tool.
- Loaded: 31 documents (30 from regulators, 1 planted test file) as 7,020 passages of at most 90 words. 5 of the 30 are superseded editions: stored, never returned.
- Search: keyword and vector search put forward 20 passages each, reciprocal rank fusion merges them, a cross-encoder re-scores the best 20, and passages under the relevance threshold (3.0) are dropped. At most 4 come back.
- Citations: the model cites passages by id; code prints each cited passage in full with its document, date, page and address. A sentence with no figure id and no passage id blocks the answer.
- On 26 development questions (written by Claude, not the golden set): 12 of 16 answerable questions get their passage, and 0 of 10 unanswerable questions get any passage.
- PostgreSQL with pgvector now runs from a project-local copy: PostgreSQL 17.6 unpacked to `data/pgsql`, pgvector 1.0.0 compiled from source with Visual Studio 2022. Docker is still not installed.
- 182 tests pass.

## Stage 4: what is done

- `llm.py`, `agent.py`, `facts.py`, `number_check.py`, `compose.py`, `ask.py`, `prompts/system_v1.txt`, `models/Modelfile`.
- Metric questions are answered end to end from the command line: `python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"`.
- The model is `qwen3.5:9b` through Ollama's OpenAI-compatible endpoint, built as `bank-qwen` with an 8,192-token context.
- Limits: 6 model calls and 120 seconds per question.
- Tried by hand on 11 real questions: 6 answered correctly, 5 refused correctly, after three prompt and code fixes described in the walkthrough. That is a smoke test, not a measurement; stage 6 measures.
- 148 tests pass. The loop tests use a scripted stand-in for the model.

## Stage 3: what is done

- `tenants.yaml`, `permissions.py`, `tool_schemas.py`, `tools.py`, `mcp_server.py`.
- Three tools: `find_bank`, `list_metrics`, `get_metric`. `search_guidance` is added in stage 5.
- A request for a bank outside the caller's list is refused, tested directly and through a real MCP server process.
- 116 tests pass.

## Stage 2: what is done

- `metrics.yaml`: ten metrics and the 15 FDIC fields they use, each field with the FDIC's own title and description.
- Validation of the file (`metrics.py`) and of each request (`metric_query.py`). The request is a metric name, bank certificate numbers or a state, and quarter ends. Nothing else is accepted.
- One query shape, values computed as total numerator over total denominator, rounded half-up to the metric's decimals.
- All ten metrics match hand-worked values for five banks at 2026-09-30 (50 values), and for those five as a group (10 values).
- The seven ratios match what the FDIC published for those banks across 12 quarters: 396 comparisons agree, and 24 are the zero-loan case where the FDIC publishes 0 and this project says "not defined".
- On all 3,756 rows, each published FDIC ratio equals 100 x numerator / denominator.

## Stage 1: what is done

- Client for the FDIC API: one request per second, retries with 2, 4, 8, 16 second waits, every raw response saved under `data/raw/`.
- Scope: active banks headquartered in WI or OK with total assets under $10 billion, for the 12 quarter ends from 2023-12-31 to 2026-09-30.
- Loaded: 313 institutions (150 WI, 163 OK) and 3,756 financial rows (313 banks x 12 quarters). Both equal the API's own counts.
- Reload: a second run sent 0 requests and left the database contents the same.
- A read-only database role (`bank_reader`) exists and is tested: it can SELECT and cannot INSERT, UPDATE, DELETE or CREATE.

## Open items

1. **Docker cannot run on this PC at the moment.** The owner approved installing it on 2026-12-17. Two things stand in the way, and both need the owner at the keyboard:
   - Windows refuses to start any WSL virtual machine (`ERROR_NO_SYSTEM_RESOURCES`), which Docker Desktop depends on. It fails the same way with a 2 GB memory cap and from a normal terminal, so it is not a memory-size or sandbox problem. The PC has been up since 2026-11-26; a restart is the usual cure.
   - Installing Docker Desktop needs an administrator prompt and acceptance of Docker's licence terms.
   After a restart: `winget install Docker.DockerDesktop`, then `docker compose up -d`, `python -m bankassist.initdb`, `python -m bankassist.load`, `python -m pytest`. Until then everything runs on PostgreSQL 17.6 directly on Windows (program files in `data/pgsql`, unpacked from the PostgreSQL installer zip; pgvector 1.0.0 built from source into it; data in `data/pg-standin`; port 5433), and `docker-compose.yml` remains unrun. To start the stand-in:
   `data\pgsql\bin\pg_ctl.exe -D data\pg-standin -o "-p 5433 -c listen_addresses=127.0.0.1" -l data\pg-standin.log start`
2. **Three development questions fail** in the baseline run: D01, D04 (search does not return a short glossary definition) and U04 (see item 3). One holdout question fails: H25 (the model declines to confirm a figure and looks nothing up). H06 passes since 380c364 (see the fourth review).
2a. **Runs are not exactly repeatable.** Same versions, different wording between runs, and once a different pass count (46 and 45, trial prompt v4). Cause not established. On the final design four runs agreed on all 50 questions.
2b. **Retrieval misses 4 of 16 tuning questions.** Short glossary definitions that share a passage with other definitions score low (the efficiency ratio's definition scores 1.53 against a threshold of 3.0).
3. **Which passage is quoted is the model's choice, and nothing but the expected phrases checks it.** Quoting (decision 19) closed the old hole: a quotation is the stored text, so it cannot be reversed or cut. It can still be the wrong passage, or one more than needed: H18 quotes one right passage and one about a different, tax-adjusted ratio; U04 quotes regulator passages about sweep accounts when asked about a desk note the tenant may not read. A fix to try: a second, separate relevance check of each chosen passage against the question, measured on the 15 document questions before it is kept.
3b. **The model can still choose a figure for the wrong period.** The kind of figure is enforced since 380c364; the period is only a hint (decision 26). The reading rules were tested on 69 phrasings written for the tests and two reviewers' probes, not on questions from real users. If they read a question wrongly, the cost is one extra model call, not a refusal. Measuring this needs questions the rules were not written against.
3a. **The owner's own questions.** Neither question set was written by a person, and both have now been used for development (decision 29). Twenty to thirty questions from the owner, run once, would be the first number that can be called a measurement without a caveat.
4. **Banks that closed or merged.** The scope is banks active today. A bank that merged away during the 12 quarters is not loaded, so a past-quarter state total leaves it out.

## Notes for later stages

- When the FDIC data is refreshed, `tests/hand_checked.yaml` must be redone. A test fails with that message if the loaded data version is not `risview_20261119164126`.
- The stage 4 number post-check should compare against `MetricValue.value`, which is already rounded for display, so the answer text and the tool result hold the same digits.
- The metrics file version (`c4e914efe90b` today) is ready for stage 7's trace spans.

## Measurements so far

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
| Falsified copies caught, quoting design | development 549 of 549 (32 ways); holdout 262 of 262 |
| Same, after the third review (38 ways) | development 618 of 618; holdout 298 of 298 |
| Fourth review, 380c364: development | 47, 47 (release pass); LangGraph 47; median 2.2 s |
| Fourth review, 380c364: holdout (now development data) | 24, 24, 24 (release pass); H06 passes; H25 declines |
| Drafts sent back by the question check in those 6 runs | 3 of 225 questions, all H06, all the kind of figure; the period hint never fired |
| Falsified copies caught, 41 ways | development 729 of 729; holdout 370 of 370 |
| Review script `review/bank_review_round4.py` | 14 of 14 (on e554458: 5 of 14) |
| Tests | 508 pass |
| Structured-request experiment (not adopted) | development 46, 46, 46 (T01 gate); holdout 23, 23, 23 (H15); variant without required period: 47; 22, 22, 22 |
