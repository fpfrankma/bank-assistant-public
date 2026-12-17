# Plan

The full brief, including the hard rules and how to work with the owner, is in [BRIEF.md](BRIEF.md).
One stage at a time. Each stage ends with a stop, and the next starts only when the owner says so.

**Current stage: 1 is finished and waiting for the owner's review. Stage 2 has not started.**

| Stage | Build | Status |
| --- | --- | --- |
| 1 | Loader: fetch, cache and store institutions and financials | Done 2026-12-17, with one caveat (database runtime, below) |
| 2 | Metrics layer: definitions file, validation, query builder | Not started |
| 3 | Tools and MCP server with permission checks | Not started |
| 4 | Agent loop, written by hand, with the number post-check | Not started |
| 5 | Document retrieval: chunking, hybrid search, threshold, re-ranker, citations | Not started |
| 6 | Evaluation harness and release gate | Not started |
| 7 | Tracing, and measured serving numbers | Not started |
| 8 | Optional: rebuild the stage 4 loop in LangGraph | Not started |

## Stage 1: what is done

- Client for the FDIC API: one request per second, retries with 2, 4, 8, 16 second waits, every raw response saved under `data/raw/`.
- Scope: active banks headquartered in WI or OK with total assets under $10 billion, for the 12 quarter ends from 2023-12-31 to 2026-09-30.
- Loaded: 313 institutions (150 WI, 163 OK) and 3,756 financial rows (313 banks x 12 quarters). Both equal the API's own counts.
- Reload: a second run sent 0 requests (9 answered from cache) and left the database contents byte-for-byte the same.
- A read-only database role (`bank_reader`) exists and is tested: it can SELECT and cannot INSERT, UPDATE, DELETE or CREATE.
- 24 tests pass.

## Decisions waiting for the owner

1. **Database runtime.** The brief says PostgreSQL with pgvector through Docker Compose. Docker is not installed on this PC, and WSL (which Docker Desktop needs) refused to start during this stage with "insufficient system resources". `docker-compose.yml` is written and has never been run. Stage 1 was verified against PostgreSQL 17.6 running directly on Windows, using the program files already in `data/pgsql` with a separate data folder (`data/pg-standin`) on port 5433. That copy has no pgvector, so it cannot carry stage 5. Options: install Docker Desktop before stage 2, or continue on the stand-in through stage 4 and install Docker before stage 5. The stand-in is stopped. To start it from the project folder:
   `& "data\pgsql\bin\pg_ctl.exe" -D data\pg-standin -o "-p 5433 -c listen_addresses=127.0.0.1" -l data\pg-standin.log start`
2. **Banks that closed or merged.** The scope is banks that are active today. A bank that was open in 2024 and has since merged away is not loaded, so a peer-group total for a past quarter leaves it out. Including such banks means deciding how to treat a bank with fewer than 12 quarters.
3. **Commits.** The repository is initialised and nothing is committed yet.

## Notes for stage 2

- Both gross loans (`LNLSGR`) and net loans (`LNLSNET`) are loaded. Which one "total loans" means is the owner's call. The FDIC's published loan-to-deposit ratio (`LNLSDEPR`) uses net loans.
- The API's definition file gives a full description for only some fields (ASSET, DEP, EQ, NETINC, ROA, ROE). For the others it gives a title only, for example `ERNAST5: TOTAL EARNING ASSETS-CAVG5I`. The metrics file will need the FDIC's fuller definitions from another public source, and the meaning of the "CAVG5" averages must be confirmed there, not assumed.
- Income fields (`NIM`, `NETINC`, `NONII`, `NONIX`, `NTLNLS`) appear to be year-to-date amounts. This must be confirmed from the definitions before any ratio is annualised.
- The 26 loaded financial fields are a first choice made to avoid a second fetch. Adding a field means one line in `fields.py`, one column in `db/schema.sql`, and a `--refresh` load (9 requests).

## Measurements so far

| What | Value |
| --- | --- |
| Institutions loaded | 313 |
| Financial rows loaded | 3,756 |
| API requests for a full load | 9 |
| Full load, empty cache | 12.9 s |
| Full load, from cache | 3.5 s |
| Raw response cache on disk | 2.1 MB |
| FDIC data versions | `institutions_20261211100007`, `risview_20261119164126` |
