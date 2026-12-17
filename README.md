# Bank-data assistant

Work in progress. Stage 1 of 8 is finished. See [PLAN.md](PLAN.md) for status and [WALKTHROUGH.md](WALKTHROUGH.md) for how each stage works.

## What it does

So far: loads public FDIC data for 313 Wisconsin and Oklahoma banks, 12 quarters each, into PostgreSQL. The assistant itself is built in stages 2 to 7.

## How to run it

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
docker compose up -d                          # PostgreSQL 17 with pgvector on port 5433
.venv\Scripts\python -m bankassist.initdb     # tables and the read-only role
.venv\Scripts\python -m bankassist.load       # fetch, store, compare counts
.venv\Scripts\python -m pytest
```

The Compose file has not been run yet on this machine (Docker is not installed). Any PostgreSQL 15 or later on port 5433 with a `bank` database owned by `bank_owner` works for stages 1 to 4.

## How it was tested, and the results

| What | Value |
| --- | --- |
| Institutions loaded | 313, equal to the API's count |
| Financial rows loaded | 3,756, equal to the API's count |
| Reload | 0 API requests, database contents unchanged |
| Tests | 24 pass |

Still to be measured: retrieval recall on the golden set, time to first token, tokens per second, memory used by the model.

## What still fails

Filled in at the end.
