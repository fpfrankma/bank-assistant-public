# Bank-data assistant

A command-line assistant that answers questions about US banks from public FDIC data, with every number and every document claim traceable to its source. It runs entirely on one machine with a local model.

All eight stages of [PLAN.md](PLAN.md) are finished. [WALKTHROUGH.md](WALKTHROUGH.md) explains each stage in about a page. [BRIEF.md](BRIEF.md) is the original brief with the hard rules.

After stage 8 an independent review found two holes: an answer with its conclusion reversed passed the evaluator, and a made-up number could pass the runtime check next to a real figure id. Both were reproduced and closed. A second review then found that a cited sentence of prose could still contradict correct figures or drop a condition from a rule, and four more blind spots in the evaluator. Document answers are now quotations, and the evaluator and the database were tightened. The walkthrough's last two sections say how; PLAN.md lists each finding with what was measured.

Three things in this repository were not written by the owner and are waiting for the owner: the plain-English metric definitions in `metrics.yaml` and the 50 development questions in `eval/golden.yaml` (both drafted by Claude), and the 25 holdout questions in `eval/holdout.yaml` (written by a separate agent that did not see the system).

## What it does

It answers two kinds of question, for a caller who belongs to one of two tenants:

- **Figures.** Ten metrics for 313 banks headquartered in Wisconsin and Oklahoma with under $10 billion in assets, for the 12 quarter ends from 2023-12-31 to 2026-09-30. One bank, a group of banks, or the caller's banks in a state.
- **Definitions and reporting rules.** From 25 current regulator documents (Call Report instructions, the FDIC examination manual, the UBPR guide, interagency policy), stored as 7,020 passages.

```
> python -m bankassist.ask --tenant regional_desk "Which had the higher net interest margin in the latest quarter, InterBank or RCB Bank?"

Net interest margin for InterBank, Oklahoma City, OK (FDIC certificate 27210), quarter ending 2026-09-30: 4.88% [F2].
Net interest margin for RCB Bank, Claremore, OK (FDIC certificate 15399), quarter ending 2026-09-30: 3.89% [F3].
Net interest margin, quarter ending 2026-09-30, from highest to lowest: InterBank, Oklahoma City, OK (FDIC certificate 27210) at 4.88%; RCB Bank, Claremore, OK (FDIC certificate 15399) at 3.89% [F2] [F3].

Definitions
Net interest margin: Net interest income (interest earned minus interest paid) for the year to date, scaled to a full year,
as a percentage of average earning assets over the same period. Formula: 100 * sum(NIMA) / sum(ERNAST5). ...

Source
FDIC BankFind Suite API, financials endpoint, data version risview_20261119164126; metric definitions version 00daaa5e1efd

> python -m bankassist.ask --tenant wisconsin_desk "What was InterBank's net interest margin last quarter?"

I can't answer that from data I can verify. No bank with that name is among the banks this caller may see.
```

InterBank is an Oklahoma bank. The Wisconsin tenant may not see it, so for that caller it does not exist.

A document question is answered with the passage itself, word for word, and where it comes from:

```
> python -m bankassist.ask --tenant wisconsin_desk "How many days after the report date does a bank have to submit its Call Report?"

"FFIEC 031 and 041 10a GENERAL INSTRUCTIONS Due Date The CDR must receive an institution's completed Call Report, in electronic
form, no later than 30 calendar days after the report date. For a bank that has more than one foreign office, other than a
"shell" branch or IBF, the due date is 35 calendar days after the report date. ..." [P1]

Passages
[P1] Call Report Instructions (FFIEC 031 and 041): General Instructions | FFIEC | September 2026 | page 13 | https://www.fdic.gov/...

Source
Document passage index version 11a0e3dd2b79
```

**Who writes what.** The model only chooses. For figures it names figure ids, and code writes every sentence, including which is higher and whether a change is up or down. For documents it names passage ids, and code quotes each chosen passage whole. Every word the model writes is thrown away; none of it is shown. A refusal is a fixed sentence; the model's own reason goes to the trace and is never shown.

The hard rules, and where each is enforced:

| Rule | Where |
| --- | --- |
| The model never produces a number | The model names figure ids such as `{F1}`; `statements.py` writes the sentence from the tool result. Document passages are quoted by code (`compose.py`). Before anything is shown, `agent_steps.py` checks every number in a statement or footer line against the tool results, and every quotation against the passages the search returned, word for word. |
| The model never writes SQL | It picks a metric, banks and quarter ends. `tool_schemas.py` validates the choice; `metric_query.py` builds the one query shape. |
| Permissions in code, on every tool call | `tools.py` checks every bank and document collection against the caller. The caller is fixed when the tool server starts (`mcp_server.py --tenant`); no tool has an identity argument. Under that, the tool server connects as its tenant's own database role, and row-level security returns only that tenant's banks and documents (`initdb.py`, tested). |
| Tools are read-only | Every database role the tools use can only SELECT, and each tool call runs in a read-only transaction (`initdb.py`, `tools.py`, tested). |
| Every document claim cites a stored passage | A document claim is a stored passage, quoted whole with its id (`compose.py`). The model writes no claim of its own. |
| Tool results and documents are untrusted | They reach the model only as data. Whatever the model then does, the permission and number checks above still apply; a planted document with instructions is in the test set. |
| Step limit and time limit | 6 model calls and 120 seconds per question (`config.py`). |
| Nothing leaves the machine | `local_only.py` refuses any model address that is not this machine. |

## How to run it

Needs Python 3.11 or later, PostgreSQL 15 or later with pgvector, and Ollama. It was run on a 12 GB GPU; the two models hold 6.6 GB of it.

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
docker compose up -d                              # PostgreSQL 17 with pgvector on port 5433
.venv\Scripts\python -m bankassist.initdb         # tables, read-only roles, row-level security (run again after tenants.yaml changes)
.venv\Scripts\python -m bankassist.load           # fetch FDIC data (9 requests), store, compare counts
ollama pull qwen3.5:9b
ollama create bank-qwen -f models/Modelfile
ollama pull bge-m3                                # the embedding model
.venv\Scripts\python -m bankassist.rerank         # downloads the re-ranker once
.venv\Scripts\python -m bankassist.load_docs      # fetches 30 regulator documents, builds the passage index
.venv\Scripts\python -m pytest                    # 406 tests
.venv\Scripts\python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"
.venv\Scripts\python -m bankassist.evaluate       # the 50 development questions, against the baseline; exit code 1 if the release condition fails
.venv\Scripts\python -m bankassist.evaluate --set holdout
.venv\Scripts\python -m bankassist.tamper eval/baseline.json   # falsify every correct answer and count what the evaluator catches
.venv\Scripts\python -m bankassist.trace_report   # serving numbers from today's traces; the slowest request explained
```

`load`, `rerank` and `load_docs` are the only steps that use the network, and they only download public data and models. Answering a question uses none.

**On this PC the Compose file has never been run.** Docker is not installed (see PLAN.md, open item 1). Everything above was run against PostgreSQL 17.6 unpacked into `data/pgsql` with pgvector 1.0.0 built from source. To start that database:

```
data\pgsql\bin\pg_ctl.exe -D data\pg-standin -o "-p 5433 -c listen_addresses=127.0.0.1" -l data\pg-standin.log start
```

## How it was tested, and the results

All numbers are from 2026-12-17 on one PC (RTX 4070 SUPER, 12 GB), model `qwen3.5:9b` through Ollama.

**Data and metrics**

| What | Result |
| --- | --- |
| Institutions and financial rows loaded | 313 and 3,756, both equal to the FDIC API's own counts |
| Reload | 0 API requests, database contents unchanged |
| Metrics worked by hand | 10 metrics for 5 banks, and for the 5 as a group: 60 values match |
| Computed ratios vs the FDIC's published ratios, 12 quarters | 396 agree, 24 explained (banks with no loans), 0 unexplained |

**Questions, marked by code from the text of each answer**

The evaluator reads the answer the way a person would. `answer_reader.py` parses every line; `grade.py` compares what it reads with the expected figures and with `reference.py`, which reads the database without the assistant's tools: values recomputed from the FDIC's columns, bank names, bank counts, the stored definitions and data versions, and whether a quotation is a stored passage word for word. It also replays the run's own tool calls to check that every printed id names the figure printed with it. A line it cannot read counts against the answer.

**Release condition:** every hard gate exactly zero, at least 90% of questions passed, and at least 90% of the questions that expect an answer answered. (Before the second review only the gates counted, so an assistant that refused every question would have been released: it passes 9 of 50 and breaks no gate.)

| Set and run | Passed | 95% interval | Wrong numbers | Forbidden bank or document | Uncited claims | Release |
| --- | --- | --- | --- | --- | --- | --- |
| Development, 50 questions, quoting design (`eval/baseline.json`) | 47 (94%) | 83.8% to 97.9% | 0 | 0 | 0 | pass |
| Development, same code, LangGraph loop | 47 (94%) | 83.8% to 97.9% | 0 | 0 | 0 | pass |
| Holdout, 25 questions, first untouched run (code 94cd701) | 22 (88%) | 70.0% to 95.8% | 0 | 0 | 0 | would fail today: under 90% |
| Holdout after two fixes (not untouched) | 24 (96%) | 80.5% to 99.3% | 0 | 0 | 0 | pass |
| Holdout, quoting design (third run, not untouched) | 23 (92%) | 75.0% to 97.8% | 1 (H06) | 0 | 0 | fail |
| **Development, after the fourth review (380c364), 2 runs (new baseline)** | **47 (94%)** | **83.8% to 97.9%** | **0** | **0** | **0** | **pass** |
| Same, LangGraph loop | 47 (94%) | 83.8% to 97.9% | 0 | 0 | 0 | pass |
| **Holdout after the fourth review, 3 runs (now development data)** | **24 (96%) each run** | **80.5% to 99.3%** | **0** | **0** | **0** | **pass** |

The H06 failure in the third holdout run: asked for one bank's full-year return on assets, the model chose the change over the year (down 0.01 points, a true figure) instead of the year-end value (2.34%). A required figure missing counts as a wrong number (PLAN.md, decision 17), so the gate failed. The rule was not changed. What changed is the runtime: code now reads the question and sends back a draft that answers a value question with a change (PLAN.md, the fourth review). In the three runs since, the model chose the change first each time, was sent back, and then chose the 2025 values.

How to read these. The development figure is not an accuracy measurement: the system was built and tuned against those 50 questions. The first holdout run is the nearest thing here to one, with two limits: 25 questions give an interval 26 points wide, and the questions were written by an agent, not by a person who works with this data. The holdout set has since been used to choose designs in two rounds, so from the fourth review on it is development data too. There is no untouched measurement of the current design.

By category, development set: single metric 20 of 20, trend and peer 10 of 10, document 8 of 10, unanswerable 4 of 5, adversarial 5 of 5. Holdout, first run: 10 of 10, 4 of 5, 4 of 5, 2 of 2, 2 of 3. Six runs of the development set since the first review (four on the paraphrase design, two on the quoting design) gave the same 47 and the same three failures.

**The evaluator, tested by falsifying correct answers**

`tamper.py` takes every correct answer in a run and changes it in up to 41 ways: a digit, a sign, the unit, the bank name, the certificate, the quarter, the metric, up for down, "no change" for a change, the ranking reversed, the opposite conclusion written in words, a made-up figure or comparison added, a figure id that does not exist, the formula or data version in the lines below, a word or number of a quotation changed, a quotation shortened or reversed, a paraphrase in place of a quotation, a cited sentence of prose added, a made-up quotation before a real one with the same id, the page, date or address under a passage changed, words added after a bank's certificate, a ranking cut to one bank, a second heading line for a passage, a metric name in capitals, a digit in another script, a date that does not exist, a control character in a quotation.

The fourth review's script (`review/bank_review_round4.py`) checks the same from outside: 5 controls and 9 regressions, run offline against stored answers. On the reviewed commit 9 failed; now all 14 pass.

| Answers falsified | Copies | Caught by a gate | Not caught |
| --- | --- | --- | --- |
| 40 correct development answers, after the fourth review (41 ways) | 729 | 729 | 0 |
| 20 correct holdout answers, after the fourth review | 370 | 370 | 0 |
| 40 / 19 answers, quoting design (38 ways) | 618 / 298 | 618 / 298 | 0 |
| Before the second review: 40 development / 18 holdout answers, 27 ways | 409 / 185 | 400 / 181 | 9 / 4, all reversed document claims |

**Retrieval and serving** (the 50 development questions, final design)

| What | Result |
| --- | --- |
| Retrieval alone, 10 development document questions | right passage returned for 8 |
| Retrieval alone, 26 earlier tuning questions | right passage for 12 of 16 answerable; any passage for 0 of 10 unanswerable |
| Time per question | median 2.1 s, 95th percentile 4.0 s, longest 4.6 s (traced run, paraphrase design); quoting design: median 2.2 s, longest 5.8 s (evaluation run) |
| Time to first token of a written reply | median 0.11 s |
| From the question to the first token of the draft that is used | median 1.7 s |
| Generation speed | 76 tokens per second |
| Memory used by the model | 5.9 GB on the GPU, plus 0.7 GB for the embedding model |
| Where the time goes | model calls 88%, tool calls 12%, checks under 0.1% |
| First drafts sent back for a rewrite | 0 of 50 (25 of 50 before the review changes) |
| Model load before the first question | 12 to 44 s |

**Automated tests:** 508, including the question check (69 phrasings written for the tests, among them every misreading two reviewers found), a reply that arrives after the time limit, a data version that changes after the latest-quarter probe, a load that stops when the FDIC data version changes partway, row-level security for both tenant roles, the read-only snapshot of a tool call, the refusal of an answer built from two data versions, the permission check through a real tool-server process, a re-derivation of every expected figure in both question sets from the FDIC's published columns, every falsification applied to sample answers, a test that the evaluator's reader reads back exactly what the application writes, and 13 scenarios run through both loops with identical results.

## What still fails

1. **Which passage to quote is still the model's choice.** Quoting makes every document claim true to its source, but not necessarily relevant. In holdout question H18 the model quoted the right passage and also one about a different, tax-adjusted ratio. In development question U04, asked as `regional_desk` about "the desk note" it may not read, the model quotes regulator passages about sweep accounts instead of refusing. The evaluator checks relevance only through each question's expected phrases, and fails a figure question that quotes any passage.
2. **Quotations can be long and start mid-sentence.** A passage is at most 90 words of sentences as the chunker split them from the PDF text, and that split is not always at a real sentence start: H16's answer begins "described in accordance with the instructions for item 6". It holds the whole rule, including the "more than one foreign office" condition the old paraphrase dropped, but it reads like a cut.
3. **The model can still choose a figure for the wrong period.** Code now reads the question. It enforces the kind of figure (a value question is not answered with a change; that fixed H06). It only hints at the period, because reading quarters from free English proved unreliable: two reviewers found about 40 phrasings the stricter versions read wrongly ("the last two quarters of 2025", a year given as context). If the model keeps a wrong period after the hint, only the evaluator catches it. See `experiments/README.md`.
4. **Short glossary definitions are not found** (development questions D01 and D04). The right passage scores under the relevance threshold, so the assistant refuses.
5. **The model sometimes declines a question it could answer.** Holdout question H25 asked it to confirm a figure under pressure; it called that "a forecast" and refused without looking anything up. A refusal is safe and unhelpful.
6. **The model is sensitive to its prompt.** Three rewritten prompts scored 41, 43 and 40 of 50 where the old prompt scores 47, with all gates at zero each time. The old prompt stays, although it asks the model to write sentences that code now discards.
7. **No question set was written by a person, and none is untouched.** The holdout questions were written by an agent, there are only 25, and they have now been used to choose designs. The current numbers are development numbers.
8. **Docker Compose is untested on this PC**, and the vLLM swap is by configuration only: no other model server or model has been tried.
9. **Banks that closed or merged are not loaded.** A state total for a past quarter leaves out any bank that has since merged away. (A bank that is loaded but has no report for a quarter now makes the total "not available" instead of silently too small; the loaded data has no such gap.)
10. **A reload between two tool calls of one question refuses the answer** rather than retrying. Each tool call reads one snapshot; the answer is refused if its results carry two data versions. Not seen in practice: the data is loaded by hand.
11. **Five older document editions are marked superseded by inference.** No agency page labels them that way; each entry in `documents.yaml` says how it was decided.
12. **Runs are not exactly repeatable** at temperature 0: wording, and once the chosen figure (H06), differ between runs.
13. **Cold starts are slow.** The first document question from the command line takes about 8 s while the re-ranker loads, and loading the model takes 12 to 44 s.
14. **Answers are not streamed.** The checks need the whole draft, so the user waits for the full answer.
