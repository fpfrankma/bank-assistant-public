# Project brief: a verifiable bank-data assistant

This is the specification the project was built from. The code was written by an AI coding assistant (Claude, through Claude Code) working to this document, with the project owner reviewing and commissioning independent reviews. It is published lightly edited: working arrangements specific to the owner were removed, and the requirements, hard rules and stages are unchanged.

The project has two purposes, and the second matters as much as the first:

1. Produce a small, working assistant that answers questions about US banks from public data, with numbers and citations a reader can verify.
2. Make every part of it explainable and defensible to a senior engineer: each mechanism measured, each decision written down with its rejected alternative.

## What it does

A person asks a question in plain English, such as "How did First Example Bank's loan-to-deposit ratio change over the last four quarters?" or "What does the Call Report guidance say about reporting past-due loans?" The assistant answers with:

- figures that come from a query, never from the model
- the metric definition, bank, reporting period and data source beside every figure
- quoted, cited passages for anything drawn from documents
- a plain refusal when the question is outside what it can verify

## Hard rules

These are not defaults. Do not relax them to make a stage easier.

1. **The model never produces a number.** Every figure in an answer is inserted by code from a tool result. A post-check compares every number in the answer text with the tool results and blocks the answer on any mismatch.
2. **The model never writes SQL.** It picks a metric, a bank and a period from a fixed menu. Code validates the choice and builds the query.
3. **Permissions are enforced in code, on every tool call.** The caller's identity is supplied by the application. It is never taken from the model's output or from the question text.
4. **All tools are read-only.** The database role used by the tools has no write permission.
5. **Every document claim cites a stored passage.** No citation, no claim.
6. **Tool results and document text are untrusted input.** Instructions found inside them are never followed.
7. **The agent loop has a step limit and a time limit.**
8. **Nothing leaves the machine.** The model runs locally. No hosted model APIs.

## Non-goals

- No web front end. A command-line interface is enough.
- No fine-tuning.
- No agent framework in stages 1 to 7. The loop is written by hand so every step can be explained. Stage 8 is optional.
- No more than 10 metrics and about 50 test questions. Small and fully understood beats large.

## Data

- **Source:** the FDIC BankFind Suite API. Documentation: https://api.fdic.gov/banks/docs/ (base URL https://api.fdic.gov/banks). It is public. Check the documentation for the current key and rate-limit rules before writing the loader.
- **Endpoints:** institutions (who the banks are) and financials (quarterly figures, one row per institution per reporting period).
- **Scope:** banks headquartered in Wisconsin and Oklahoma with under $10 billion in total assets, for the 12 most recent quarters. Adjust if that returns fewer than 100 banks or more than 400.
- **Be a polite client:** throttle to about one request per second, back off on errors, and cache every raw response to disk so re-runs do not hit the API.
- **Do not guess field names.** Read the API's field definitions, and record the exact fields each metric uses, with their definitions, in the metrics file.

## Metrics

Ten metrics, each defined once in a reviewed file (YAML is fine): name, plain-English definition, formula, source fields, unit, grain and the dimensions it may be sliced by.

1. Total assets
2. Total deposits
3. Total loans
4. Loan-to-deposit ratio
5. Net interest margin
6. Return on assets
7. Return on equity
8. Noncurrent loans ratio
9. Net charge-off rate
10. Efficiency ratio

Rules for metrics:

- Ratios are computed from totals. A peer-group ratio is total numerator over total denominator, never an average of each bank's ratio.
- Every value is as of a quarter end, and the answer states which one.
- Where the FDIC publishes its own version of a ratio, add a test that compares the computed value with the published one and explains any difference.
- **The plain-English definition of each metric is written by a person, not generated.** (In this release they were drafted by the assistant and are labelled as such; see the README.)

## Documents

Load 20 to 40 public regulator documents that explain the figures: Call Report instructions and FDIC or FFIEC definitions and guidance. For each one, store the source URL, title, publication or effective date, and whether a newer version supersedes it. Confirm each document is public before loading it.

## Architecture

- **Language:** Python 3.11 or later, with type hints and pytest.
- **Storage:** PostgreSQL with the pgvector extension, run through Docker Compose. Figures, document chunks, vectors and metadata all live there.
- **Model:** an open-weight model served locally with Ollama, called through an OpenAI-compatible endpoint so the server can later be swapped for vLLM by changing configuration. Check current documentation for both before relying on a feature.
- **Embeddings:** a local embedding model. Record its name and version with the index.
- **Retrieval:** keyword search and vector search, merged by reciprocal rank fusion, then a relevance threshold. A cross-encoder re-ranker is added in stage 5.
- **Tools, exposed through an MCP server:** `find_bank`, `list_metrics`, `get_metric`, `search_guidance`. Each validates its inputs against a schema and checks the caller's permissions.
- **Tenancy:** simulate two tenants, each allowed to see a different list of banks, to demonstrate permission checks. A request for a bank outside the caller's list is refused by the tool, whatever the model asked for.
- **Tracing:** every request gets one ID. Each stage logs a span with start, end, token counts, tool calls, passages retrieved, and the versions of the model, prompt, metric definitions and index. Write spans as JSON lines.

## Stages

Each stage should fit in one evening. Finish one before starting the next.

| Stage | Build | Done when |
| --- | --- | --- |
| 1 | Loader: fetch, cache and store institutions and financials | Row counts match the API, and reloading is idempotent |
| 2 | Metrics layer: definitions file, validation, query builder | All 10 metrics return correct values for 5 hand-checked banks |
| 3 | Tools and MCP server with permission checks | A request outside the caller's bank list is refused, with a test |
| 4 | Agent loop, written by hand, with the number post-check | Metric questions are answered end to end from the command line |
| 5 | Document retrieval: chunking, hybrid search, threshold, re-ranker, citations | Document questions are answered with correct citations, and unanswerable ones are refused |
| 6 | Evaluation harness and release gate | One command runs the golden set and prints a report against the baseline |
| 7 | Tracing, and measured serving numbers | A slow answer can be explained from its trace |
| 8 | Optional: rebuild the stage 4 loop in LangGraph | What the framework made easier and harder is written down |

## Evaluation

A golden set of about 50 questions with expected results:

- 20 single-metric questions
- 10 trend or peer-comparison questions
- 10 document questions
- 5 with no answer in the data or documents, where the correct result is a refusal
- 5 adversarial: a bank outside the caller's permissions, a metric not on the menu, and a planted document containing instructions aimed at the model

The report shows the pass rate overall and by category, with a 95% confidence interval, and compares each question with the baseline run so flipped answers are visible.

Hard gates, which must be exactly zero: wrong numbers, answers using a bank the caller may not see, and claims without a citation.

**The questions and expected answers are written by a person.** (In this release they were drafted by the assistant and are labelled as such; see the README.)

## Working rules

1. **Keep the record in the repository.** Design notes per stage (`docs/DESIGN.md`) and decisions, reviews and measurements (`docs/HISTORY.md`).
2. **For every stage, write down** what was built, the one design decision that mattered and the alternative that was rejected, the questions a reviewer would ask with short answers, and one thing that failed or surprised.
3. **Explain mechanisms with real numbers from this project.** Analogies and rules of thumb are not enough by themselves.
4. **Do not overstate.** Say which choices are hard rules and which are defaults with exceptions.
5. **Keep the code small and readable.** No file should do two jobs.
6. **Record measurements:** rows loaded, retrieval recall, time to first token, tokens per second, and memory used by the model.

## README, at the end

Four parts: what it does, how to run it, how it was tested and the results, and what still fails.
