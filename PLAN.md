# Plan

The full brief, including the hard rules and how to work with the owner, is in [BRIEF.md](BRIEF.md).
One stage at a time. Each stage ends with a stop, and the next starts only when the owner says so.

**Current stage: 4 is finished. The owner said on 2026-12-17 to continue autonomously, so the stop after each stage is lifted and stage 5 is next.**

| Stage | Build | Status |
| --- | --- | --- |
| 1 | Loader: fetch, cache and store institutions and financials | Done 2026-12-17 |
| 2 | Metrics layer: definitions file, validation, query builder | Done 2026-12-17 |
| 3 | Tools and MCP server with permission checks | Done 2026-12-17 |
| 4 | Agent loop, written by hand, with the number post-check | Done 2026-12-17 |
| 5 | Document retrieval: chunking, hybrid search, threshold, re-ranker, citations | Next |
| 6 | Evaluation harness and release gate | Not started |
| 7 | Tracing, and measured serving numbers | Not started |
| 8 | Optional: rebuild the stage 4 loop in LangGraph | Not started |

## Decisions Claude made on 2026-12-17, at the owner's request

The owner delegated these. They were the owner's to make under the brief, so each is listed here to be reviewed or overruled.

1. **The ten metric definitions** in `metrics.yaml` were drafted by Claude. The owner should rewrite them in their own words.
2. **Total loans is gross** (`LNLSGR`). The loan-to-deposit ratio uses net loans (`LNLSNET`), as the FDIC's published ratio does, and its definition says so. Net is gross minus the allowance for loan losses (checked for five banks).
3. **A state total covers only the caller's banks in that state**, and the result states how many banks that is.
4. **Two tenants:** `wisconsin_desk` (all 150 WI banks) and `regional_desk` (the 20 largest in each state).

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
   After a restart: `winget install Docker.DockerDesktop`, then `docker compose up -d`, `python -m bankassist.initdb`, `python -m bankassist.load`, `python -m pytest`. Until then everything runs on PostgreSQL 17.6 directly on Windows (program files from `data/pgsql`, data in `data/pg-standin`, port 5433), and `docker-compose.yml` remains unrun. To start the stand-in:
   `& "data\pgsql\bin\pg_ctl.exe" -D data\pg-standin -o "-p 5433 -c listen_addresses=127.0.0.1" -l data\pg-standin.log start`
2. **Banks that closed or merged.** The scope is banks active today. A bank that merged away during the 12 quarters is not loaded, so a past-quarter state total leaves it out.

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
| Tests | 148 pass |
| Model | qwen3.5:9b, 8,192-token context, 5.9 GB on the GPU (RTX 4070 SUPER, 12 GB) |
| One metric question, model already loaded | 3 model calls, about 3,600 prompt and 100 completion tokens, about 3 s |
| Model load before the first question | 12 to 44 s |
| One tool call, direct | about 4 ms |
| Start an MCP server, list tools, one call | about 3.7 s |
