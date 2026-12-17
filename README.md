# Bank-data assistant

Work in progress. Stages 1 to 7 of 8 are finished. See [PLAN.md](PLAN.md) for status and [WALKTHROUGH.md](WALKTHROUGH.md) for how each stage works.

## What it does

So far: loads public FDIC data for 313 Wisconsin and Oklahoma banks, 12 quarters each, into PostgreSQL, and computes ten defined metrics for a bank, a group of banks or a state. The assistant itself is built in stages 3 to 7.

## How to run it

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
docker compose up -d                          # PostgreSQL 17 with pgvector on port 5433
.venv\Scripts\python -m bankassist.initdb     # tables and the read-only role
.venv\Scripts\python -m bankassist.load       # fetch, store, compare counts
.venv\Scripts\python -m pytest
.venv\Scripts\python -m bankassist.show_metric return_on_assets --cert 20296 --quarters 4
ollama create bank-qwen -f models/Modelfile   # needs Ollama and the qwen3.5:9b model
ollama pull bge-m3                             # the embedding model
.venv\Scripts\python -m bankassist.rerank       # downloads the re-ranker once
.venv\Scripts\python -m bankassist.load_docs    # fetches the 30 regulator documents and builds the passage index
.venv\Scripts\python -m bankassist.evaluate     # runs the golden set and prints the report against the baseline
.venv\Scripts\python -m bankassist.trace_report # serving numbers from today's traces, and the slowest request explained
.venv\Scripts\python -m bankassist.ask --tenant wisconsin_desk "What was Johnson Bank's return on assets in the latest quarter?"
```

The Compose file has not been run yet on this machine (Docker is not installed). Any PostgreSQL 15 or later on port 5433 with a `bank` database owned by `bank_owner` works for stages 1 to 4.

## How it was tested, and the results

| What | Value |
| --- | --- |
| Institutions loaded | 313, equal to the API's count |
| Financial rows loaded | 3,756, equal to the API's count |
| Reload | 0 API requests, database contents unchanged |
| Metrics hand-checked | 10 metrics x 5 banks, plus the five as a group: 60 values match |
| Computed vs FDIC-published ratios | 396 agree, 24 explained (banks with no loans), 0 unexplained |
| Permission check | a bank outside the caller's list is refused, directly and over MCP |
| Tests | 254 pass |
| Golden set (50 questions), baseline run | 46 pass (92%, 95% interval 81.2% to 96.8%); all three hard gates are zero |
| Documents loaded | 31, as 7,020 passages |
| Retrieval on 26 development questions | right passage for 12 of 16 answerable; any passage for 0 of 10 unanswerable |
| Retrieval alone on the 10 golden document questions | right passage for 8 |
| Time per question | median 2.6 s, 95th percentile 3.9 s |
| Time to first token of a written reply | median 0.10 s |
| Generation speed | 76 tokens per second |
| Memory used by the model | 5.9 GB on the GPU, plus 0.7 GB for the embedding model |


## What still fails

Filled in at the end.
