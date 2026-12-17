# Plan

The full brief, including the hard rules and how to work with the owner, is in [BRIEF.md](BRIEF.md).
One stage at a time. Each stage ends with a stop, and the next starts only when the owner says so.

**Current stage: 2 is finished and waiting for the owner's review. Stage 3 has not started.**

| Stage | Build | Status |
| --- | --- | --- |
| 1 | Loader: fetch, cache and store institutions and financials | Done 2026-12-17 |
| 2 | Metrics layer: definitions file, validation, query builder | Done 2026-12-17, except the ten plain-English definitions, which are the owner's to write |
| 3 | Tools and MCP server with permission checks | Not started |
| 4 | Agent loop, written by hand, with the number post-check | Not started |
| 5 | Document retrieval: chunking, hybrid search, threshold, re-ranker, citations | Not started |
| 6 | Evaluation harness and release gate | Not started |
| 7 | Tracing, and measured serving numbers | Not started |
| 8 | Optional: rebuild the stage 4 loop in LangGraph | Not started |

## The owner's to-do before stage 3

1. **Write the ten definitions.** In `metrics.yaml`, each metric has `definition: ""`. One or two plain sentences each. The test `test_every_metric_has_a_definition` is marked as an expected failure until they are all filled in.
2. **Total loans: gross or net?** `total_loans` currently uses gross loans and leases (`LNLSGR`). The loan-to-deposit ratio uses net loans (`LNLSNET`) because that is the FDIC's published formula. So today "total loans" divided by "total deposits" does not equal the loan-to-deposit ratio. For Johnson Bank at 2026-09-30: gross 5,466,302, net 5,389,558. Either keep it and say so in the definitions, or switch `total_loans` to net (one line in `metrics.yaml`, plus the five expected values in `tests/hand_checked.yaml`).
3. **Spot-check the hand sheet.** `tests/hand_checked.yaml` was produced by a script from the raw API responses, not by a person with a calculator. Redoing three or four of its `work` lines by hand, or looking the banks up on the FDIC's BankFind site by certificate number, would make "hand-checked" literally true.
4. **A question for stage 3: state totals and permissions.** A tenant will be allowed to see a list of banks. Should that tenant be able to ask for a whole-state total, which includes banks outside their list? Three options: allow it (a state total reveals no single bank), refuse it, or redefine "state" for that tenant as the banks in the state that they may see. The third is the safest and makes the same question return different numbers for different tenants.

## Stage 2: what is done

- `metrics.yaml`: ten metrics and the 15 FDIC fields they use, each field with the FDIC's own title and description.
- Validation of the file (`metrics.py`) and of each request (`metric_query.py`). The request is a metric name, bank certificate numbers or a state, and quarter ends. Nothing else is accepted.
- One query shape, values computed as total numerator over total denominator, rounded half-up to the metric's decimals.
- All ten metrics match hand-worked values for five banks at 2026-09-30 (50 values), and for those five as a group (10 values).
- The seven ratios match what the FDIC published for those banks across 12 quarters: 396 comparisons agree, and 24 are the zero-loan case where the FDIC publishes 0 and this project says "not defined".
- On all 3,756 rows, each published FDIC ratio equals 100 x numerator / denominator.
- 88 tests pass; 1 is the expected failure for the missing definitions.

## Stage 1: what is done

- Client for the FDIC API: one request per second, retries with 2, 4, 8, 16 second waits, every raw response saved under `data/raw/`.
- Scope: active banks headquartered in WI or OK with total assets under $10 billion, for the 12 quarter ends from 2023-12-31 to 2026-09-30.
- Loaded: 313 institutions (150 WI, 163 OK) and 3,756 financial rows (313 banks x 12 quarters). Both equal the API's own counts.
- Reload: a second run sent 0 requests and left the database contents the same.
- A read-only database role (`bank_reader`) exists and is tested: it can SELECT and cannot INSERT, UPDATE, DELETE or CREATE.

## Open decisions carried forward

1. **Database runtime.** Docker is still not installed on this PC, and `docker-compose.yml` has never been run. Stages 1 and 2 were verified against PostgreSQL 17.6 running directly on Windows (program files from `data/pgsql`, data in `data/pg-standin`, port 5433). That copy has no pgvector, so Docker must be installed before stage 5. To start the stand-in from the project folder:
   `& "data\pgsql\bin\pg_ctl.exe" -D data\pg-standin -o "-p 5433 -c listen_addresses=127.0.0.1" -l data\pg-standin.log start`
2. **Banks that closed or merged.** The scope is banks active today. A bank that merged away during the 12 quarters is not loaded, so a past-quarter state total leaves it out. Unchanged since stage 1.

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
| Tests | 88 pass, 1 expected failure |
