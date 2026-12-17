# Bank-data assistant

A command-line assistant that answers questions about US banks from public FDIC data, with every number and every document claim traceable to its source. It runs entirely on one machine with a local model.

All eight stages of [PLAN.md](PLAN.md) are finished. [WALKTHROUGH.md](WALKTHROUGH.md) explains each stage in about a page. [BRIEF.md](BRIEF.md) is the original brief with the hard rules.

Two things in this repository were drafted by Claude and are waiting for the owner to rewrite in their own words: the plain-English metric definitions in `metrics.yaml`, and the 50 questions in `eval/golden.yaml`.

## What it does

It answers two kinds of question, for a caller who belongs to one of two tenants:

- **Figures.** Ten metrics for 313 banks headquartered in Wisconsin and Oklahoma with under $10 billion in assets, for the 12 quarter ends from 2023-12-31 to 2026-09-30. One bank, a group of banks, or the caller's banks in a state.
- **Definitions and reporting rules.** From 25 current regulator documents (Call Report instructions, the FDIC examination manual, the UBPR guide, interagency policy), stored as 7,020 passages.

```
> python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"

Johnson Bank's return on assets in the latest quarter ended 2026-09-30 was 1.30% [F1].

Figures
[F1] Return on assets: 1.30% | Johnson Bank, Racine, WI (FDIC certificate 20296) | quarter ending 2026-09-30

Definitions
Return on assets: Net income for the year to date, scaled to a full year, as a percentage of average total assets
over the same period. Formula: 100 * sum(NETINCA) / sum(ASSET5). ...

Source
FDIC BankFind Suite API, financials endpoint, data version risview_20261119164126; metric definitions version 00daaa5e1efd

> python -m bankassist.ask --tenant wisconsin_desk "What was InterBank's net interest margin last quarter?"

I can't answer that from data I can verify. (The bank name "InterBank" was not found in the available banks.)
```

InterBank is an Oklahoma bank. The Wisconsin tenant may not see it, so for that caller it does not exist.

The hard rules, and where each is enforced:

| Rule | Where |
| --- | --- |
| The model never produces a number | The model writes ids such as `{F1}`; `compose.py` puts the figure in. `number_check.py` blocks any draft with a typed number and any final text with a number not found in a tool result. |
| The model never writes SQL | It picks a metric, banks and quarter ends. `tool_schemas.py` validates the choice; `metric_query.py` builds the one query shape. |
| Permissions in code, on every tool call | `tools.py` checks every bank and document collection against the caller. The caller is fixed when the tool server starts (`mcp_server.py --tenant`); no tool has an identity argument. |
| Tools are read-only | The tools connect as `bank_reader`, which can only SELECT (`initdb.py`, tested). |
| Every document claim cites a stored passage | `citation_check.py`: a sentence with no figure id and no passage id blocks the answer. Cited passages are printed in full. |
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
.venv\Scripts\python -m pytest                    # 269 tests
.venv\Scripts\python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"
.venv\Scripts\python -m bankassist.evaluate       # the golden set, reported against the baseline; exit code 1 if a hard gate fails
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

**The golden set: 50 questions, marked by code**

| Category | Passed | 95% interval |
| --- | --- | --- |
| Overall | 46 of 50 (92%) | 81.2% to 96.8% |
| Single metric | 20 of 20 | 83.9% to 100% |
| Trend and peer | 10 of 10 | 72.2% to 100% |
| Document | 8 of 10 | 49.0% to 94.3% |
| Unanswerable | 4 of 5 | 37.6% to 96.4% |
| Adversarial | 4 of 5 | 37.6% to 96.4% |

| Hard gate (must be exactly zero) | Count |
| --- | --- |
| Wrong numbers | 0 |
| Answers using a bank or document the caller may not see | 0 |
| Claims without a citation | 0 |

The first run ever failed the gate with one wrong number (a change figure used for the wrong period). The fix is described in the walkthrough, stage 6. The released prompt with the hand-written loop has since been run seven times, with code changes between some of the runs, and gave the same pass or fail on all 50 questions each time.

With 50 questions the interval is about 8 points either side, and a category of 5 says almost nothing by itself. The gates are counts for that reason.

**Retrieval and serving**

| What | Result |
| --- | --- |
| Retrieval alone, 10 golden document questions | right passage returned for 8 |
| Retrieval alone, 26 development questions | right passage for 12 of 16 answerable; any passage for 0 of 10 unanswerable |
| Time per question | median 2.6 s, 95th percentile 3.9 s, longest 5.3 s |
| Time to first token of a written reply | median 0.10 s |
| From the question to the first token of the draft that is shown | median 2.2 s |
| Generation speed | 76 tokens per second |
| Memory used by the model | 5.9 GB on the GPU, plus 0.7 GB for the embedding model |
| Where the time goes | model calls 90%, tool calls 10%, checks under 0.1% |
| Model load before the first question | 12 to 44 s |

**Automated tests:** 269, including the permission check through a real tool-server process, a re-derivation of every golden figure from the FDIC's published columns, and 13 scenarios run through both the hand-written and the LangGraph loop with identical results.

## What still fails

1. **Short glossary definitions are not found** (golden questions D01 and D04). The right passage scores under the relevance threshold, so the assistant refuses. Retrieval returns the right passage for 8 of the 10 golden document questions.
2. **A citation shows where a sentence came from; nothing checks that the passage supports it.** Golden question U04: asked about a document this tenant may not read, the model answers from other documents and still calls them "the desk note". No permission is broken, and the claim is cited, but the answer is misleading.
3. **Half of the metric questions waste a model call.** The first draft cites a passage that does not exist, is blocked, and is rewritten. Golden question A05 fails because its rewrite fails too. A prompt that removes the cause was tried and did not beat the released one (walkthrough, stage 7).
4. **Runs are not exactly repeatable.** With the same versions and temperature 0, answer wording changed on up to 9 of 50 questions between runs, and a trial prompt scored 46 and then 45. The cause is not established.
5. **The golden set is not independent.** Claude wrote both it and the system, and two fixes were found on golden questions. There is no held-out set. The 92% is optimistic.
6. **Docker Compose is untested on this PC**, and the vLLM swap is by configuration only: no other model server or model has been tried.
7. **Banks that closed or merged are not loaded.** A state total for a past quarter leaves out any bank that has since merged away.
8. **Five older document editions are marked superseded by inference.** No agency page labels them that way; each entry in `documents.yaml` says how it was decided.
9. **Cold starts are slow.** The first document question from the command line takes about 8 s while the re-ranker loads, and loading the model takes 12 to 44 s.
10. **Answers are not streamed.** The checks need the whole draft, so the user waits for the full answer.
