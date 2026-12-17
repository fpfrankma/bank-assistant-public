# Plan

The full brief, including the hard rules and how to work with the owner, is in [BRIEF.md](BRIEF.md).
One stage at a time. Each stage ends with a stop, and the next starts only when the owner says so.

**All eight stages are finished (2026-12-17).** The owner said on 2026-12-17 to continue autonomously, so the stop after each stage was lifted. What is left is the owner's: read the decisions below, rewrite the metric definitions and the golden set in their own words, and get Docker running.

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
11. **Prompt v3 stays the released prompt.** Two trial prompts (`system_v4_not_adopted.txt`, `system_v5_not_adopted.txt`) cut wasted model calls and did not beat v3 on the golden set.
12. **Answers are not streamed to the user.** The checks need the whole draft first.
13. **The hand-written loop stays the default.** The LangGraph loop gives the same results and is selected with `--loop langgraph`.
8. **Every sentence of every answer must carry a figure id or a passage id.** The brief requires this for document claims; applying it to all sentences is this project's choice.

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
2. **Four golden questions fail** in the baseline run: D01, D04, U04, A05. See the walkthrough, stage 6.
2a. **Runs are not exactly repeatable.** Same versions, different wording on up to 9 of 50 answers, and once a different pass count (46 and 45, trial prompt v4). Cause not established.
2c. **Half of the metric questions waste a model call** on a first draft that cites a passage that does not exist. See the walkthrough, stage 7.
2b. **Retrieval misses 4 of 16 development questions.** Short glossary definitions that share a passage with other definitions score low (the efficiency ratio's definition scores 1.53 against a threshold of 3.0).
3. **A citation shows where a sentence came from; nothing checks that the passage supports the sentence.** Seen once by hand: asked as `regional_desk` about "the desk note", which that tenant cannot read, the model answered from regulator passages and still called them "the desk note".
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
| Tests | 269 pass |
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
| Golden set, baseline run | 46 of 50 pass (92%, 95% interval 81.2% to 96.8%); wrong numbers 0, forbidden banks 0, uncited claims 0 |
| Golden set by category | single metric 20/20, trend and peer 10/10, document 8/10, unanswerable 4/5, adversarial 4/5 |
| Retrieval alone on the 10 golden document questions | right passage returned for 8 |
| Full evaluation run, before the keyword search fix | 165 s for 50 questions; median 2.5 s a question (metric 2.5 s, document 6.9 s) |
| Full evaluation run, baseline | 125 s for 50 questions, 154 model calls |
| Time per question | median 2.6 s, 95th percentile 3.9 s, longest 5.3 s |
| Time to first token of a written reply | median 0.10 s |
| From the question to the first token of the draft that is shown | median 2.2 s, longest 4.2 s |
| Time for the model to ask for a tool | median 0.71 s |
| Generation speed | 76 tokens per second |
| Memory held by the models | chat model 5.9 GB and embedding model 0.7 GB, on the GPU |
| Where the time went | model calls 90%, tool calls 10%, checks under 0.1% |
| One document search, warm | median 0.8 s: keyword 13 ms, embedding and vector 276 ms, re-ranking 424 ms |
| One document question from the command line, after the background load | about 8 s |
| Tokens for the 50 questions | about 284,000 in, 6,400 out |
| Golden set through the LangGraph loop | 46 of 50, same four failures, all gates zero |
| Time outside the steps, per question | hand-written 3 ms, LangGraph 8 ms (medians) |
