# Bank-data assistant

A command-line assistant that answers questions about US banks from public FDIC data and regulator guidance. Every figure in an answer is written by code from a database query, and every document claim is a stored passage quoted word for word. The language model only chooses which figures and passages answer the question. Everything runs on one machine with a local model.

The project is a study in making an LLM application **verifiable**: hard rules enforced in code rather than in the prompt, an evaluator that reads the answer text independently of the system it marks, and a falsification suite that attacks the evaluator itself.

- **Scope:** 313 banks headquartered in Wisconsin and Oklahoma with under $10 billion in assets, ten metrics, 12 quarter ends (2023-12-31 to 2026-09-30), and 25 current regulator documents. With five superseded editions, which search never returns, and one test file they are stored as 7,037 passages.
- **Stack:** Python 3.11+, PostgreSQL with pgvector, Ollama (`qwen3.5:9b` for chat, `bge-m3` for embeddings), a cross-encoder re-ranker, and tools served over MCP. LangGraph is optional.
- **Status:** complete. Eight build stages, five independent reviews and five experiments, all recorded in [docs/](docs/).

## How an answer is made

```mermaid
flowchart LR
    U["Question<br/>+ tenant, fixed by the application"] --> L["Agent loop<br/>agent.py / agent_steps.py<br/>6 model calls, 120 s"]
    L <-->|"chat (local only)"| M["Local model<br/>Ollama, qwen3.5:9b"]
    L -->|tool calls| S["MCP tool server<br/>mcp_server.py, tools.py<br/>schema check, permission check"]
    S -->|"one read-only snapshot per call"| D[("PostgreSQL + pgvector<br/>row-level security per tenant")]
    S --> R["Document search<br/>keyword + vector, rank fusion,<br/>cross-encoder, threshold"]
    R --> D
    L -->|"figure ids + passage ids only"| C["Composer<br/>statements.py, compose.py<br/>code writes every sentence"]
    C --> K{"Checks<br/>numbers, quotations,<br/>kind of figure asked for"}
    K -->|pass| A["Answer"]
    K -->|"fail (after one rewrite)"| F["Fixed refusal"]
    L -.-> T["Trace (JSON lines)"]
    FD["FDIC BankFind API"] -.->|load.py| D
    RD["Regulator documents"] -.->|load_docs.py| D
```

1. The caller's tenant is fixed when the application starts the tool server. No tool has an identity argument, so neither the model nor the question can choose it.
2. The model calls four read-only tools: `find_bank`, `list_metrics`, `get_metric` and `search_guidance`. Each tool validates its arguments against a JSON Schema, and refuses a bank the caller may not see or leaves it out of the query. The database then applies row-level security as a second, independent layer.
3. Each figure in a tool result gets an id (`F1`, `F2`, …) and each passage gets an id (`P1`, …). The model's draft is read only for those ids. Its sentences are discarded.
4. Code writes one fixed sentence per figure, takes "up" or "down" from the sign, ranks figures when two compare, and quotes each chosen passage whole. A footer gives the definitions, the formula and the exact data versions.
5. Before anything is shown, every number is checked against the tool results and every quotation against the passages the search returned. A rule-based reading of the question also checks that a question asking only for values was not answered with a change. A failed draft is sent back once. If it fails again, the answer is a fixed refusal.

### The hard rules, and where each is enforced

| Rule | Enforcement |
| --- | --- |
| The model never produces a number | The model names figure ids. `statements.py` writes the sentence from the tool result, and `agent_steps.py` checks every number against the tool results before display. Numbers inside passages are hidden from the model and restored by code. |
| The model never writes SQL | It picks a metric, banks and quarter ends. `tool_schemas.py` validates the choice, and `metric_query.py` builds the only query shape there is, with parameters. |
| Permissions are checked in code on every tool call | `tools.py` checks every bank and document collection. Under that, each tenant has its own database role and row-level security (`initdb.py`). Both layers are tested. |
| Tools are read-only | Every tool's role can only SELECT, and every call runs in a `REPEATABLE READ, READ ONLY` transaction. An answer whose results carry two data versions is refused. |
| Every document claim cites a stored passage | A document claim *is* a stored passage, quoted whole with its id and source (`compose.py`). The model writes no claim of its own. |
| Tool output and documents are untrusted | They reach the model only as tool messages. The permission and number checks hold whatever the model does. A planted document containing instructions is part of the test set. |
| Step and time limits | 6 model calls and 120 seconds per question, checked again when each reply arrives. |
| Nothing leaves the machine | `local_only.py` refuses any model address that is not this machine, and requests to the model server ignore proxy settings in the environment. LangGraph's hosted tracing is switched off before import. |

## Example interactions

These are real outputs from commit 0a68fad (no later commit changes how answers are written). Long lines are wrapped here, and the definition is shortened (`...`). The last line of each is the status line `ask` prints after the answer.

```
> python -m bankassist.ask --tenant regional_desk "Which had the higher net interest margin in the latest quarter, InterBank or RCB Bank?"

Net interest margin for InterBank, Oklahoma City, OK (FDIC certificate 27210), quarter ending 2026-09-30: 4.88% [F2].
Net interest margin for RCB Bank, Claremore, OK (FDIC certificate 15399), quarter ending 2026-09-30: 3.89% [F3].
Net interest margin, quarter ending 2026-09-30, from highest to lowest: InterBank, Oklahoma City, OK (FDIC certificate 27210) at 4.88%; RCB Bank, Claremore, OK (FDIC certificate 15399) at 3.89% [F2] [F3].

Definitions
Net interest margin: Net interest income (interest earned minus interest paid) for the year to date, scaled to a full year,
as a percentage of average earning assets over the same period. Formula: 100 * sum(NIMA) / sum(ERNAST5). ...

Source
FDIC BankFind Suite API, financials endpoint, data version risview_20261119164126; metric definitions version 4110262da702

[answered; 4 model calls, 5 tool calls, 7902+284 tokens, 4.9 s; model warm-up 0.6 s; trace 5553aeaa343f444b]
```

The model chose F2 and F3. Code wrote every word above, including which bank is higher.

The same bank, asked by the other tenant, which may not see Oklahoma banks:

```
> python -m bankassist.ask --tenant wisconsin_desk "What was InterBank's net interest margin last quarter?"

I can't answer that from data I can verify. No bank with that name is among the banks this caller may see.

[refused: model_declined; 2 model calls, 1 tool calls, 3391+47 tokens, 1.4 s; model warm-up 0.1 s; trace 3713a075584b4345]
```

A document question is answered with the passage itself and where it comes from:

```
> python -m bankassist.ask --tenant wisconsin_desk "How many days after the report date does a bank have to submit its Call Report?"

"FFIEC 031 and 041 10a GENERAL INSTRUCTIONS Due Date The CDR must receive an institution’s completed Call Report, in electronic
form, no later than 30 calendar days after the report date. For a bank that has more than one foreign office, other than a
“shell” branch or IBF, the due date is 35 calendar days after the report date. If the due date falls on a weekend or holiday,
the report must be received on the next business day. No other extensions of the due date are permitted." [P1]

Passages
[P1] Call Report Instructions (FFIEC 031 and 041): General Instructions | FFIEC | September 2026 | page 13 | https://www.fdic.gov/bank-financial-reports/ffiec-031-and-041-general-instructions-september-2026.pdf

Source
Document passage index version 11a0e3dd2b79

[answered; 2 model calls, 1 tool calls, 4075+95 tokens, 6.0 s; model warm-up 0.1 s; trace 8c89996f061f4d9a]
```

## Measured results

All measurements are from one PC with an RTX 4070 SUPER (12 GB), with `qwen3.5:9b` served by Ollama at temperature 0. Each run file in `eval/runs/` records the versions of the code, model, prompt, metric definitions, passage index and data that produced it. Four early files have no code version, and 26 were made with uncommitted changes (`+changes`).

**Data and metrics**

| Check | Result |
| --- | --- |
| Institutions and financial rows loaded | 313 and 3,756, both equal to the API's own counts. A reload changes nothing. |
| Ten metrics for five banks and their group, computed from raw API responses by a separate script without the metrics code (the script is not in this repo; the arithmetic is written out in `tests/hand_checked.yaml`) | 60 of 60 match |
| Computed ratios against the FDIC's published ratios, the same five banks, seven ratios, 12 quarters | 396 agree, 24 explained (one bank without loans), 0 unexplained |

**Question sets, marked by code from the answer text**

The evaluator (`answer_reader.py`, `grade.py`) parses every line of an answer as a reader would. It compares what it reads with expected figures and with `reference.py`, which recomputes values from the FDIC's own columns without using the assistant's tools. The **release condition** has three hard gates, each of which must be exactly zero: wrong numbers, answers using a bank or document the caller may not see, and uncited claims. It also requires at least 90% of questions passed and at least 90% of answer-expected questions answered.

| Set | Runs | Passed | 95% interval | Hard gates | Release |
| --- | --- | --- | --- | --- | --- |
| Development, 55 questions (`eval/golden.yaml`) | 3, hand-written loop | 53 (96%) each | 87.7% to 99.0% | 0 / 0 / 0 | pass |
| Development, 50 questions, LangGraph loop, before the experiments | 1 (code 8221dd0) | 47 (94%) | 83.8% to 97.9% | 0 / 0 / 0 | pass |
| Second set, 25 questions (`eval/holdout.yaml`) | 1, after the experiments | 24 (96%) | 80.5% to 99.3% | 0 / 0 / 0 | pass |
| Second set, first run, before any use for development | 1 (code 94cd701) | 22 (88%) | 70.0% to 95.8% | 0 / 0 / 0 | below today's 90% floor |

Measured on 2026-12-19, after five experiments (see `docs/DESIGN.md`), as recorded in each run file: development runs `eval/runs/2026-12-19T135936.json` to `T140607.json` (code 349ba72; the prompt trial that followed was reverted, so the code is the same), and one run of the second set, `T142445-holdout.json`. The development set gained five compound questions (C01 to C05), each needing a figure and a definition. Before the experiments the same design scored 47 of 50 in three runs; the glossary-entry passages of experiment 3 added D04, and the new set's C03. Run `python -m bankassist.multirun` on run files to see what varied between them. How to read these numbers:
- The system was tuned on the development set, so 96% is not an accuracy estimate.
- The second set was written by a separate agent that never saw the code. Its first run (88%) is the nearest thing here to an unseen measurement. One of its 22 passes was wrong: H16 left out a condition ("more than one" foreign office), which the marking of that time did not notice. Since then it has been used to fix defects and to choose between designs, so it is now development data too.
- Neither set was written by a person.

**The evaluator, attacked**

`tamper.py` takes every correctly answered question and falsifies the answer in up to 44 ways. Examples: a digit, sign, unit, bank, certificate, quarter or metric; up for down; a reversed ranking; an added made-up figure or cited sentence; an invented id; a changed formula or data version; an edited, shortened or paraphrased quotation; a wrong page or address; a digit in another script; an impossible date; a control character; a passage id with a leading zero.

| Answers falsified | Falsified copies | Caught by a hard gate |
| --- | --- | --- |
| 46 correct development answers | 914 | 914 |
| 20 correct answers from the second set | 372 | 372 |

Two outside reviewers' scripts run offline against stored answers. `review/bank_review_round4.py` has 5 controls and 9 regressions, and `review/bank_release_checks.py` has 4 controls and 9 checks. All pass now. On the commits they reviewed, every regression and check failed.

**Serving** (225 traced questions on commit 8221dd0, before the experiments)

| Measure | Result |
| --- | --- |
| Time per question | median 2.2 s, 95th percentile 3.8 s, longest 5.8 s |
| Time to first token of a written reply | median 0.12 s |
| Generation speed | 76 tokens per second |
| GPU memory | 5.9 GB chat model, 0.7 GB embedding model |
| Where the time goes | model calls 89%, tool calls 11%, checks under 0.1% |
| Retrieval alone, 10 development document questions | right passage returned for 7 (D01, D04 and D07 missed); 8 since experiment 3 (D04 found) |

The answer is not streamed: the checks need the whole draft before anything is shown.

## Running it

Requires Python 3.11 or later (results were produced on 3.13), PostgreSQL 15 or later with the pgvector extension, and [Ollama](https://ollama.com). The two models need about 6.6 GB of GPU memory.

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements/full.txt               # exact versions used for the results
pip install --no-deps -e .

docker compose up -d --wait                        # PostgreSQL 17 + pgvector on 127.0.0.1:5433 (see note below)
python -m bankassist.initdb                        # tables, read-only roles, row-level security
python -m bankassist.load                          # FDIC data: 9 API requests, cached under data/raw/

ollama pull qwen3.5:9b && ollama create bank-qwen -f models/Modelfile
ollama pull bge-m3
python -m bankassist.rerank                        # downloads the re-ranker once
python -m bankassist.load_docs                     # fetches the regulator documents, builds the passage index

python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"
```

Only `load`, `rerank` and `load_docs` use the network, and they only download public data and models. Answering a question uses none. The database passwords in `config.py` and `docker-compose.yml` are local development defaults. To use others, set `BANK_READER_PASSWORD` and `BANK_TENANT_PASSWORD`, put the same passwords into `BANK_READER_DSN`, and run `initdb` again. For the owner, set `BANK_OWNER_PASSWORD` before the first `docker compose up` and put it into `BANK_OWNER_DSN`. The model servers have to be on this machine, which is checked; the address of the database is not, so keep that local too.

**Note on Docker Compose.** The Compose file uses the official `pgvector/pgvector:pg17` image, but it has not been run: the development machine could not start Docker's virtual machine. Every result above was produced against PostgreSQL 17.6 with pgvector 1.0.0 installed directly on the host, on port 5433.

## Verifying

**Offline, in about a minute (no database, model or GPU).** CI runs exactly this on every push.

```bash
pip install -r requirements/ci.txt && pip install --no-deps -e .
python -m pytest -m "not db"                       # 434 tests
python review/bank_review_round4.py                # 14 checks against the stored answers in eval/
python review/bank_release_checks.py               # 13 checks: question reading, refusals, ids, local-only clients
```

**Full**, with the database loaded and the models available:

```bash
python -m pytest                                   # all 657 tests
python -m bankassist.evaluate                      # 55 development questions; exit code 1 if the release condition fails
python -m bankassist.evaluate --set holdout        # the second set
python -m bankassist.evaluate --loop langgraph     # the same, through the LangGraph loop
python -m bankassist.multirun --runs 3             # three runs, with the range passed and the questions that changed
python -m bankassist.evaluate --set human_holdout  # questions written by a person; empty until they are written
python -m bankassist.tamper eval/baseline.json     # falsify every correct answer; count what the evaluator catches
python -m bankassist.trace_report                  # serving numbers from today's traces; the slowest request explained
```

The figures expected by the questions and the tests are those of FDIC data version `risview_20261119164126`, with 2026-09-30 as
the latest quarter. The loader always fetches what is live, so after the FDIC publishes a new quarter or corrects an old one, a
fresh clone loads other data: tests and questions that expect these figures then fail, and `tamper` reports the stored answers it
can no longer test. That says nothing about the assistant itself.

## Limitations

- **A change in a ratio is the difference between the two printed values.** Both are rounded to two decimals first, so the change can be off by up to 0.01 percentage points, and a smaller change prints as "no change (0.00 percentage points)".
- **The choice of passage is still the model's.** A quotation is the stored passage word for word (the text extracted from the regulator's file, without running headers), but it can be the wrong passage, or one more than needed. Relevance is checked only through each question's expected phrases.
- **The search does not know which document a question names.** Asked by the regional desk what "the desk note" says, the assistant quotes public passages on the same topic. The note itself stays out of reach, but the answer is to a different question (U04). A general fix, resolving a named document the way `find_bank` resolves a bank, is proposed in `docs/DESIGN.md`, experiment 5.
- **Quotations can be long and start mid-sentence.** Passages are about 90 words at most, split from PDF text. Quotation marks inside a passage are printed as single ones.
- **The period is read from the question but not enforced.** Code enforces the *kind* of figure in one direction: a question with no change word is not answered with a change alone. A question that names a trend or a comparison ("over time", "compare", "versus") is not checked at all, so it can be answered with a change alone. A question with a change word may be answered with either kind, because the word may be background ("Rates rose in 2024. What was the ROA in 2025?"). Quarters named in free English proved too unreliable to enforce, so a mismatch only triggers a hint to the model. A wrong-period answer is caught by the evaluator, not the runtime.
- **A definition worded differently from the question is missed.** D01 asks for a time deposit's shortest maturity; the glossary answers in terms of withdrawals within six days and never says "maturity" there, so its passage scores under the relevance threshold and the assistant refuses. Since glossary entries became passages of their own, short definitions buried among other terms are found (D04, C03).
- **The model sometimes declines answerable questions,** and it is sensitive to its prompt. Three rewritten prompts scored 41, 43 and 40 of 50 against 47 for the released one, with all gates at zero each time.
- **The prompt still asks for a sentence about each passage,** although code discards those words and quotes the passage whole. A version that asks only for the passage ids (`prompts/system_v9_not_adopted.txt`) kept the release condition but newly failed two questions in all three runs. Asked only to choose, the model chose a passage without the rule asked about (D03). The changed wording also made it refuse a definition question as an unlisted metric (D09). Writing the sentence seems to make the model read the passages, so the released prompt keeps it.
- **Not exactly repeatable.** At temperature 0, wording and occasionally the chosen figure vary between runs.
- **No person-written questions, and no untouched set.** The metric definitions and both question sets were drafted by AI. The specification asks for a person to write them, and the project owner chose to keep the AI drafts. Both sets have been used for development.
- **Coverage.** Banks that closed or merged are not loaded, so past-quarter state totals leave them out. Five older document editions are marked superseded by inference. A data reload during a question refuses the answer rather than retrying. The vLLM swap is by configuration only and untested.
- **Cold starts.** Loading the model takes 12 to 44 s. The first document question takes about 8 s while the re-ranker loads.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/bankassist/` | Loader, metrics layer, tools and MCP server, agent loops, retrieval, composer and checks, evaluator, tracing |
| `metrics.yaml`, `tenants.yaml`, `documents.yaml` | The metric menu with FDIC field definitions, the two simulated tenants, the document list |
| `prompts/` | The released prompt (`system_v3.txt`) and the trial prompts that were measured and not adopted (v7 was not kept) |
| `eval/` | Question sets, the baseline run, the evaluation runs (one failed run, made with the wrong database, was left out: see `docs/DESIGN.md`), and a traced slow answer |
| `tests/` | 657 tests; those marked `db` need the loaded database, and never change what they did not create |
| `review/` | Two independent reviewers' regression scripts, run offline against stored answers |
| `experiments/` | Designs that were built, measured and rejected, with their numbers |
| `docs/SPECIFICATION.md` | The specification the project was built from, including the eight hard rules |
| `docs/DESIGN.md` | One section per build stage and per review: the decision that mattered, the rejected alternative, what failed |
| `docs/HISTORY.md` | Every review finding and what was done, the 35 design decisions, open items, and the full measurement log |
| `docs/COMMIT_MAP.md` | New ids for the commit ids quoted in the documents and run files, which predate a history rewrite |

## How it was built

The code and documentation were written by Claude (Anthropic's AI model) through Claude Code, working to the specification in `docs/SPECIFICATION.md`. The project owner directed the work and commissioned five independent reviews. Each review finding was reproduced before it was fixed, and each fix was measured. Design decisions and disagreements with reviewers are recorded with their evidence in `docs/HISTORY.md`.

Data comes from the FDIC BankFind Suite API, which is public. The regulator documents are fetched from their publishers' websites, and none is in this repository; the stored answers in `eval/` quote passages from them, with their source. `reference/fdic_api/` holds the FDIC's own API definition files. The one document here (`documents/planted/`) is a test file written for this project.

## License

MIT. See [LICENSE](LICENSE). It covers the code and documentation in this repository. FDIC data and regulator documents are fetched from their publishers at run time and are not included.
