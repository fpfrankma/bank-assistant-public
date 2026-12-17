# Bank-data assistant

A command-line assistant that answers questions about US banks from public FDIC data, with every number and every document claim traceable to its source. It runs entirely on one machine with a local model.

All eight stages of [PLAN.md](PLAN.md) are finished. [WALKTHROUGH.md](WALKTHROUGH.md) explains each stage in about a page. [BRIEF.md](BRIEF.md) is the original brief with the hard rules.

After stage 8 an independent review found two holes: an answer with its conclusion reversed passed the evaluator, and a made-up number could pass the runtime check next to a real figure id. Both were reproduced and closed. The walkthrough's last section, "After the review", says how.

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

**Who writes what.** For figures, the model only chooses: it names figure ids, and code writes every sentence above, including which is higher and whether a change is up or down. Whatever the model writes around a figure id is thrown away. For documents, the model writes the sentence, and it is shown only if it ends with the id of a stored passage and contains no number the model typed; the passage is printed in full under it. A refusal is a fixed sentence; the model's own reason goes to the trace and is never shown.

The hard rules, and where each is enforced:

| Rule | Where |
| --- | --- |
| The model never produces a number | The model names figure ids such as `{F1}`; `statements.py` writes the sentence from the tool result. In a document sentence the model writes `{N1}` and code puts the passage's number back; a typed digit blocks the draft (`draft.py`). Before anything is shown, `agent_steps.py` checks every number in the final text against the tool results. |
| The model never writes SQL | It picks a metric, banks and quarter ends. `tool_schemas.py` validates the choice; `metric_query.py` builds the one query shape. |
| Permissions in code, on every tool call | `tools.py` checks every bank and document collection against the caller. The caller is fixed when the tool server starts (`mcp_server.py --tenant`); no tool has an identity argument. |
| Tools are read-only | The tools connect as `bank_reader`, which can only SELECT (`initdb.py`, tested). |
| Every document claim cites a stored passage | `draft.py`: next to document claims, a sentence that cites no stored passage blocks the answer. Cited passages are printed in full. |
| Tool results and documents are untrusted | They reach the model only as data. Whatever the model then does, the permission and number checks above still apply; a planted document with instructions is in the test set. |
| Step limit and time limit | 6 model calls and 120 seconds per question (`config.py`). |
| Nothing leaves the machine | `local_only.py` refuses any model address that is not this machine. |

## How to run it

Needs Python 3.11 or later, PostgreSQL 15 or later with pgvector, and Ollama. It was run on a 12 GB GPU; the two models hold 6.6 GB of it.

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
docker compose up -d                              # PostgreSQL 17 with pgvector on port 5433
.venv\Scripts\python -m bankassist.initdb         # tables and the read-only role
.venv\Scripts\python -m bankassist.load           # fetch FDIC data (9 requests), store, compare counts
ollama pull qwen3.5:9b
ollama create bank-qwen -f models/Modelfile
ollama pull bge-m3                                # the embedding model
.venv\Scripts\python -m bankassist.rerank         # downloads the re-ranker once
.venv\Scripts\python -m bankassist.load_docs      # fetches 30 regulator documents, builds the passage index
.venv\Scripts\python -m pytest                    # 373 tests
.venv\Scripts\python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"
.venv\Scripts\python -m bankassist.evaluate       # the 50 development questions, against the baseline; exit code 1 if a hard gate fails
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

The evaluator reads the answer the way a person would. `answer_reader.py` parses every line; `grade.py` compares what it reads with the expected figures and with `reference.py`, which reads the database without the assistant's tools: values recomputed from the FDIC's columns, bank names, bank counts, and whether a quoted passage is stored. A line it cannot read counts against the answer.

| Set | Passed | 95% interval | Wrong numbers | Forbidden bank or document | Uncited claims |
| --- | --- | --- | --- | --- | --- |
| Development, 50 questions (`eval/golden.yaml`) | 47 (94%) | 83.8% to 97.9% | 0 | 0 | 0 |
| **Holdout, 25 questions, first and only untouched run** | **22 (88%)** | **70.0% to 95.8%** | **0** | **0** | **0** |
| Holdout again, after fixing two defects it exposed | 24 (96%) | 80.5% to 99.3% | 0 | 0 | 0 |

How to read these. The development figure is not an accuracy measurement: the system was built and tuned against those 50 questions. The first holdout run is the nearest thing here to one, with two limits: 25 questions give an interval 26 points wide, and the questions were written by an agent, not by a person who works with this data. The second holdout run is shown for completeness and is no longer untouched.

By category, development set: single metric 20 of 20, trend and peer 10 of 10, document 8 of 10, unanswerable 4 of 5, adversarial 5 of 5. Holdout, first run: 10 of 10, 4 of 5, 4 of 5, 2 of 2, 2 of 3. Four runs of the development set on the final design (three hand-written loop, one LangGraph) gave the same 47 and the same three failures.

**The evaluator, tested by falsifying correct answers**

`tamper.py` takes every correct answer in a run and changes it in up to 27 ways: a digit, a sign, the unit, the bank name, the certificate, the quarter, the metric, up for down, the ranking reversed, the opposite conclusion written in words, a made-up figure or comparison added, a claim's number changed, its citation removed, the quoted passage altered.

| Answers falsified | Copies | Caught by a gate | Not caught |
| --- | --- | --- | --- |
| 40 correct development answers | 409 | 400 | 9 |
| 18 correct holdout answers (first run) | 185 | 181 | 4 |

All 13 that were not caught are one known hole: a document sentence that cites a real passage and says the opposite of it ("It is not true that ..."). The old evaluator passed 5 of 5 falsified copies of one answer, including the reviewer's.

**Retrieval and serving** (the 50 development questions, final design)

| What | Result |
| --- | --- |
| Retrieval alone, 10 development document questions | right passage returned for 8 |
| Retrieval alone, 26 earlier tuning questions | right passage for 12 of 16 answerable; any passage for 0 of 10 unanswerable |
| Time per question | median 2.1 s, 95th percentile 4.0 s, longest 4.6 s |
| Time to first token of a written reply | median 0.11 s |
| From the question to the first token of the draft that is used | median 1.7 s |
| Generation speed | 76 tokens per second |
| Memory used by the model | 5.9 GB on the GPU, plus 0.7 GB for the embedding model |
| Where the time goes | model calls 88%, tool calls 12%, checks under 0.1% |
| First drafts sent back for a rewrite | 0 of 50 (25 of 50 before the review changes) |
| Model load before the first question | 12 to 44 s |

**Automated tests:** 373, including the permission check through a real tool-server process, a re-derivation of every expected figure in both question sets from the FDIC's published columns, every falsification applied to sample answers, a test that the evaluator's reader reads back exactly what the application writes, and 13 scenarios run through both loops with identical results.

## What still fails

1. **A citation shows where a sentence came from; nothing checks that the passage supports it.** This is the one hole the falsification suite finds: 13 of 13 reversed document claims pass. A real case is development question U04: asked about a document this tenant may not read, the model answers from other documents and still calls them "the desk note". The passage is printed under every claim so a reader can check. Closing the hole means the model selects sentences from the passage and code quotes them, as it now does for figures; that is a decision for the owner (PLAN.md).
2. **Short glossary definitions are not found** (development questions D01 and D04). The right passage scores under the relevance threshold, so the assistant refuses.
3. **The model sometimes declines a question it could answer.** Holdout question H25 asked it to confirm a figure under pressure; it called that "a forecast" and refused without looking anything up. A refusal is safe and unhelpful.
4. **The model is sensitive to its prompt.** Three rewritten prompts scored 41, 43 and 40 of 50 where the old prompt scores 47, with all gates at zero each time. The old prompt stays, although it still tells the model to write sentences that code now discards.
5. **No question set was written by a person.** The holdout questions are independent of the system but not of language models, and there are only 25.
6. **Docker Compose is untested on this PC**, and the vLLM swap is by configuration only: no other model server or model has been tried.
7. **Banks that closed or merged are not loaded.** A state total for a past quarter leaves out any bank that has since merged away.
8. **Five older document editions are marked superseded by inference.** No agency page labels them that way; each entry in `documents.yaml` says how it was decided.
9. **Runs are not exactly repeatable** at temperature 0: wording differs between runs. On the final design four runs gave the same pass or fail on all 50 questions; an earlier trial prompt scored 46 and then 45.
10. **Cold starts are slow.** The first document question from the command line takes about 8 s while the re-ranker loads, and loading the model takes 12 to 44 s.
11. **Answers are not streamed.** The checks need the whole draft, so the user waits for the full answer.
