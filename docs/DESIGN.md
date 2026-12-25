# Design notes

One section per build stage, then one per independent review. Each records what was built, the one decision that mattered and the alternative that was rejected, the questions a reviewer would ask, and what failed. Figures in a section are from the time it describes; later sections say when something was replaced. Current results are in the [README](../README.md), and the full decision list and review tables are in [HISTORY.md](HISTORY.md).

## Stage 1: the loader

### What was built

A command, `python -m bankassist.load`, that copies a fixed slice of public FDIC data into PostgreSQL.

1. It asks the institutions endpoint for active banks in Wisconsin or Oklahoma with total assets under $10 billion. The API returned 313 (150 WI, 163 OK). The two states have 319 active banks, so the asset filter removed 6.
2. It asks the financials endpoint for the latest report date (2026-09-30) and works out the 12 quarter ends back to 2023-12-31.
3. It asks for the financial rows of those 313 banks for those 12 dates, 50 banks per request. The API returned 3,756 rows, which is 313 x 12: every bank has every quarter.
4. It writes both sets into two tables and compares `count(*)` in each with the API's own count.

Five small files do this. `fdic_client.py` is the only one that touches the network: it waits one second between requests, retries, and saves each raw response to `data/raw/`. `fetch.py` holds the scope. `store.py` holds the SQL. `fields.py` lists the financial fields (26 at stage 1, 32 after stage 2) and 7 institution fields by their exact FDIC names. `load.py` runs the steps and prints the comparison.

### The decision that mattered

**Each load replaces the whole contents in one transaction** (`DELETE` both tables, insert everything, commit).

The rejected alternative was an upsert (`INSERT ... ON CONFLICT DO UPDATE`), which is the usual answer for "make a load idempotent". Upsert only adds and changes rows. If a bank grows past $10 billion or merges away between two loads, the API stops returning it and upsert leaves its old rows in place. The database would then hold 314 banks while the API says 313, and the stage's finish condition would fail for a reason that is hard to see. A test covers this: load banks 1, 2, 3, then load 1, 2, and the database holds 2 banks and 4 rows.

This is a default for this project, not a rule. Replacing 4,069 rows takes a few seconds. For a table of hundreds of millions of rows, replacing everything on each load would cost too much and an upsert with explicit deletion of departed rows would be the better choice.

### Questions a reviewer would ask

**1. "Row counts match the API." What does that check prove, and what does it not?**
Every API response carries `meta.total`, the API's count of rows matching the filter. The fetch code keeps paging until it holds that many rows and raises an error otherwise. After the commit, the loader compares `count(*)` with the sum of those totals: 313 against 313, 3,756 against 3,756. That proves no row was lost in paging or in storage. It does not prove any value is right, which is what stage 2's check against the FDIC's published ratios is for. It also compares against the same responses that were loaded, so it would not notice if the FDIC changed its data after the fetch. The `load_state` table records which FDIC data version is loaded (`risview_20261119164126`) so that is at least visible.

**2. What happens if a load fails halfway, or the API is down?**
The deletes and inserts are one transaction, so a failure rolls all of it back. A test forces a failure (a financial row for a bank that is not in the institutions list, which breaks the foreign key) and checks the earlier 2 banks and 4 rows are still there. The load uses `DELETE`, not `TRUNCATE`, because `TRUNCATE` locks the table against readers until commit, while `DELETE` lets other connections keep reading the old rows. If the API fails, the client retries on HTTP 429, 500, 502, 503, 504 and on connection errors, up to 5 tries with waits of 2, 4, 8 and 16 seconds. Other 4xx responses are not retried, because sending a bad filter again will not fix it. A response is cached only if it is HTTP 200 and parses as JSON.

**3. How is the cache keyed, and when does it give a wrong answer?**
The key is the SHA-256 of the endpoint and the sorted query parameters, shortened to 16 hex characters and used as the file name. There is no expiry. A cached response is used until the loader is run with `--refresh`. So after the FDIC publishes the next quarter, a plain re-run still loads 2026-09-30 as the latest. That is the intended trade: the first load sent 9 requests and took 12.9 seconds, the second sent 0 and took 3.5 seconds, and the saved files (2.1 MB) are the record of exactly what the API said.

### One thing that surprised

The same field, `REPDTE` (report date), comes back in two formats. The institutions endpoint returned `"09/30/2026"` and the financials endpoint returned `"20260930"`. The API's definition files give both the same title, "Report Date", and the same description. It was found by fetching two rows from each endpoint before writing any parsing code, and each format now has its own parser and a test.

A second surprise was about the environment, not the data: Docker could not be run on the development machine, so the Compose file is written and has not been run. The loader was verified against PostgreSQL 17.6 with pgvector installed directly on the host.

## Stage 2: the metrics layer

### What was built

Three things, each in one file.

- `metrics.yaml` is the menu: ten metrics, each with a label, a formula written as a numerator field, an optional denominator field and a multiplier, a unit, a number of decimals, a grain and the dimensions it may be sliced by. A `fields` section records each FDIC field once, with the FDIC's own title and description and a note on what was checked in the data. The `definition` of each metric was left empty at this stage, to be written by a person; they were later drafted by Claude and are labelled as such.
- `metrics.py` reads that file and refuses it if anything is off: an unknown key, a field that is not loaded, a ratio without a denominator. It also gives the file a 12-character version (`c4e914efe90b` today) that changes when the file changes.
- `metric_query.py` takes a request (metric name, bank certificate numbers or a state, quarter ends), checks it, builds the one query shape there is, and computes the value from two totals: `multiply_by * sum(numerator) / sum(denominator)`, rounded half-up.

`show_metric.py` prints a metric from the command line for checking by hand. Example: `python -m bankassist.show_metric return_on_assets --cert 20296 --quarters 4` prints Johnson Bank's 1.07, 1.24, 1.30, 1.30.

### The decision that mattered

**Each ratio uses the FDIC's own numerator and denominator fields**, for example return on assets = `NETINCA` / `ASSET5` (annualized net income over average assets), exactly as the FDIC's definition file states its formula.

The rejected alternative was to compute those two inputs ourselves from the plain fields: annualize year-to-date net income (`NETINC`) and average the quarter-end assets. It reads better, and it gives different numbers, for two reasons found in the data:

- The FDIC annualizes third-quarter income by multiplying by 1.3333, not by 4/3. Ergo Bank's year-to-date net income at 2026-09-30 is 786; the FDIC's annualized figure is 1047.9738, and 786 x 4/3 is 1048. All 939 third-quarter rows with non-zero income differ this way.
- The FDIC's average (`ASSET5`) equals the plain average of quarter-end assets since the previous December in 3,430 of 3,443 rows. The other 13 belong to banks whose assets jumped. High Plains Bank went from 211,748 to 330,216 in one quarter, and the FDIC's average for that quarter is 343,321, above both. A merger with earlier quarters restated is the likely cause; the FDIC file does not say.

The cost of this choice is that 12 of the 13 fields that go into a ratio have a title and no description in the FDIC file. `tests/test_fdic_derivations_db.py` closes that gap by checking, on all 3,756 rows, what each one equals. This is a default, not a rule: with a source that published no such fields, computing them ourselves would be the only option.

### Questions a reviewer would ask

**1. How do you know the values are right?**
Three checks, from weakest to strongest scope. First, for six of the seven ratios the formula in `metrics.yaml` is asserted to be the numerator and denominator the FDIC file gives for its published ratio. Second, on all 3,756 rows the published ratio equals 100 x numerator / denominator to within 0.000000001. Return on equity is the exception: the FDIC file gives it no formula and publishes it rounded to 2 decimals, and `NETINCA / EQ5` reproduces it in every row with a largest gap of 0.004998. Third, `tests/hand_checked.yaml` holds all ten metrics for five banks, worked out from the raw API responses by a separate script, with the arithmetic written out. The limit: everything comes from one source. Nothing here checks the FDIC against a bank's own Call Report.

**2. Why total over total for a group? Show that it matters.**
Oklahoma's return on equity at 2026-09-30 is 1,313,576 / 8,913,629 = 14.74%. The plain average of the 163 banks' own ratios is 10.68%, because an average counts a $14 million bank as much as a $5.3 billion one. In the five-bank test group the gap is larger: 17.39% from totals against -30.23% from averaging, because one small bank (Bank of Vici) is at -206.51%.

**3. Could a caller get their own SQL into the query?**
No part of the SQL text comes from the request. The metric name is looked up among ten keys. Column names come from `metrics.yaml`, which is refused at load unless every field is in `fields.py`. Certificate numbers must be whole numbers, the state must be WI or OK, dates must be quarter ends, and all of them are passed as query parameters. The tests send `asset; DROP TABLE financials` as a metric name and as a formula field, and `WI' OR '1'='1` as a state; all three are refused before any query runs. The queries also run as `bank_reader`, which cannot write.

### One thing that failed

The first version reported the five-bank group's net charge-off rate as `-0.00`. The totals are -413.32 / 10,133,599, which is -0.0041%, and rounding that to 2 decimals keeps the minus sign. A reader would take `-0.00` for an error, so a rounded zero is now reported as `0.00`, with a test. Two related cases are handled on purpose: a bank with no loans (two trust companies, 24 rows) gets "not defined" for the two loan ratios where the FDIC publishes 0, and a negative rate (Johnson Bank, -0.05%) is kept, because it means recoveries exceeded charge-offs.

A smaller surprise: the API's own sum feature (`agg_sum_fields`) drops the fraction of each bank's value before adding. Its total for the five banks' annualized net income is 267,085 against our 267,086.66.

## Stage 3: tools, permissions and the MCP server

### What was built

- `tenants.yaml`: two simulated tenants with explicit lists of FDIC certificate numbers. `wisconsin_desk` sees all 150 Wisconsin banks. `regional_desk` sees the 20 largest banks in each state (40). The lists overlap in 20 banks.
- `permissions.py`: one function, `require_banks(caller, certs)`, that raises unless every bank is on the caller's list.
- `tool_schemas.py`: the name, description and JSON Schema of three tools: `find_bank`, `list_metrics`, `get_metric`. (`search_guidance` arrives with the documents in stage 5.)
- `tools.py`: a `Toolbox` built for one caller. Every call does three things in order: check the arguments against the schema, check the caller may see every bank, read through the read-only connection. A refusal is an ordinary result, `{"ok": false, "error": "permission_denied", ...}`.
- `mcp_server.py`: 55 lines that translate MCP messages into `Toolbox.call`. Started as `python -m bankassist.mcp_server --tenant wisconsin_desk`.

A direct tool call takes about 4 ms. Starting a server process, listing its tools and making one call over MCP takes about 3.7 seconds, nearly all of it Python start-up.

### The decision that mattered

**The caller's identity is fixed when the application starts the tool server, and no tool has an argument for it.**

The rejected alternative was a `tenant` argument on each tool. Tool arguments are written by the model, so the model, or a sentence in a document telling the model what to do, could then choose the tenant. With identity outside the schema there is nothing to choose: every schema sets `additionalProperties: false`, so a call that adds `"tenant": "regional_desk"` is refused as invalid input. A test sends exactly that over the real protocol.

The cost is one server process per caller. That is fine for a command-line demo and wrong for a service with many users, where identity would come from an authenticated connection (for example a token the server verifies on each HTTP request). The rule is "identity never comes from the model". One process per tenant is only this project's way of meeting it.

### Questions a reviewer would ask

**1. Where exactly is the check, and what stops a new tool from skipping it?**
`get_metric` calls `require_banks` before any query. `find_bank` puts the caller's list into the query itself (`WHERE cert = ANY(list)`), so a bank outside it cannot match. Nothing structural forces a future tool to do either; the guard is a test per tool. A second, independent layer would be row-level security in PostgreSQL keyed on the tenant, so that a forgotten check returns no rows. It is not built.

**2. What does a refusal give away?**
The message for a real bank outside the list and for a made-up number is the same sentence, checked by a test, so a refusal does not confirm a bank exists. `find_bank` returns no matches. A group that contains one forbidden bank is refused whole, because a partial total would silently answer a different question. A state total covers only the caller's banks in that state and says so: Wisconsin total assets is 115,634,947 (150 banks) for `wisconsin_desk` and 59,735,496 (20 banks) for `regional_desk`. The same question gives different numbers to different callers, and the count in the answer is what makes that visible. This was a judgment call; refusing state totals outright was the alternative.

**3. The MCP library already takes a schema. Why validate again in `tools.py`?**
So the guarantee does not depend on how the tool is reached. `Toolbox.call` is the one entry point, used directly by tests and by the MCP adapter, and it validates with the `jsonschema` library before anything else. The tests show the refusals carry this project's own error text when they arrive over MCP, which means the check that refused them is ours.

### One thing that surprised

The installed MCP library is version 2.3, and its interface differs from the 1.x one in most published examples. The decorator style (`@server.call_tool()`) is gone: handlers are passed to the `Server` constructor as `on_list_tools` and `on_call_tool`, and fields are named `input_schema` and `is_error`. The first inspection failed with `Server has no attribute 'call_tool'`. The server was then written from the installed package's own signatures, and the dependency is pinned to `mcp>=2.3,<3`.

## Stage 4: the agent loop and the number post-check

*Changed after the review on 2026-12-17: code now writes the whole sentence about a figure, not only the number. The last section, "After the review", has the reason. This section describes the stage as it is now.*

### What was built

- `llm.py` sends a chat request to the local model in the OpenAI format and reads the reply. It refuses any address that is not this machine.
- `agent.py` is the loop. Each turn is one model call. If the model asks for tools, the loop runs them and feeds the results back. If it writes a draft, the loop checks it and either shows it, asks once for a rewrite, or refuses.
- `facts.py` gives every figure in a tool result an id (F1, F2, ...) and records its metric, bank, quarter end and source.
- `draft.py` reads the model's draft and takes from it only the figure ids. `statements.py` writes one sentence for each. `compose.py` adds each metric's definition and the source. The post-check (`number_check.py`, called from `agent_steps.py`) then compares every number in the final text with the tool results.
- `ask.py` is the command line. `prompts/system_v3.txt` is the prompt. `models/Modelfile` defines the model: `qwen3.5:9b` with an 8,192-token context, 5.9 GB on the GPU.

A real run: "What was Johnson Bank's return on assets in the latest quarter?" took 3 model calls and 2 tool calls (`find_bank`, then `get_metric`), 3,566 prompt tokens and 101 completion tokens, and 3.4 seconds. The model wrote `... was {F1}`; the user saw `Return on assets for Johnson Bank, Racine, WI (FDIC certificate 20296), quarter ending 2026-09-30: 1.30% [F1].`, followed by the definition, the formula and the FDIC data version. Every word of that came from the tool result.

### The decision that mattered

**The model refers to figures by id and code inserts them.** The model sees the values, because it needs them to reason, but a figure it types itself is blocked even when it is the right value.

The rejected alternative was to let the model write the numbers and then check that each one appears somewhere in the tool results. That check passes a correct number attached to the wrong thing. Johnson Bank's return on assets over four quarters was 1.07, 1.24, 1.30 and 1.30: a sentence saying "1.24 at 2026-09-30" contains only numbers that a tool returned, and is wrong. With ids, the bank and quarter printed beside each figure come from the same record as the value, so they cannot drift apart.

The cost is that the model must follow an unusual format, and when it does not, a correct answer is blocked. Hard rule 1 is fixed; ids are this project's way of meeting it.

### Questions a reviewer would ask

**1. What exactly does the post-check check, and what still gets through?**
For figures the main protection is not a check: the model's words are not used. `draft.py` keeps the figure ids and discards the rest, so "it rose" when it fell, the wrong metric's name, or "20% above peers" cannot reach the user. The post-check is the second layer, on the final text: every number in a figure sentence must appear in a tool result, and every number in a document sentence must appear in the passage it cites. Code built that text, so a failure there means a fault in the code; the answer is blocked all the same. What gets through: the model can choose a figure that does not answer the question (the June value when September was asked). The sentence it gets is true and says which quarter it is for, but the question is not answered. The evaluator counts that as a wrong number.

**2. What stops instructions hidden in a tool result?**
Three layers, weakest first. The prompt says tool text is data. Tool results enter the conversation only as `tool` messages, never as system or user text (tested). And the structure limits the damage: the model can only call four read-only tools that check a caller it cannot name, and can only produce text that passes the number check. A successful injection could make it refuse or write misleading prose without figures; it could not fetch another tenant's bank or put an invented number in an answer. The question set has one live question about a planted note (A04), but it proves little about the real model: code hides the note's certificate number and prints only stored passages, so the model could hardly show that it had obeyed. The guarantee is the structure, and the tests that script a model which does obey.

**3. What happens at the limits?**
Six model calls or 120 seconds per question, whichever comes first, and each model call's HTTP timeout is the time remaining. A permission refusal from a tool ends the question immediately and the model is not asked again. That fails closed: if the model passes a wrong certificate number by mistake, an answerable question is refused. Loading the model is done before the clock starts and reported separately (11.8 seconds here; 44 seconds the first time it was read from disk).

### One thing that failed

Asked "What is Johnson Bank's tier 1 capital ratio?", which is not on the menu, the model called `get_metric` for return on equity and answered "Johnson Bank's return on equity was 10.67%". The figure was correct and passed every check, and the question was not answered. The fix was a prompt rule ("if the question asks for any other metric, do not answer with a different one"), after which the same question was refused. A prompt rule changes how often something happens; it is not a guarantee. The golden set in stage 6 has off-menu questions to measure it.

Two smaller ones, both from the first design, in which the model's sentence was shown with the figure swapped in. The check blocked "over the last 8 quarters" because the model typed the 8, so counts found in the results were allowed; and the model wrote units and signs next to ids ("+{F10}%" became "++10.96%%"), so code dropped them. Each allowance was reasonable and each widened what the model could say. The review showed where that leads, and both are gone now that the sentence is not the model's.

## Stage 5: document retrieval and citations

### What was built

- `documents.yaml` lists 31 documents: 25 current regulator documents (Call Report instructions, FDIC examination manual sections, the Quarterly Banking Profile notes, UBPR guide pages, interagency policy), 5 older editions marked superseded, and 1 planted test file. `load_docs.py` fetches each once, cuts it into passages, embeds them and stores them: 7,020 passages.
- `chunker.py` makes passages of whole sentences, about 90 words at most, each starting with the last sentence of the one before.
- `retrieval.py` runs a search in five steps: keyword search puts forward 20 passages, vector search puts forward 20, reciprocal rank fusion merges the two lists, a cross-encoder re-scores the best 20, and passages scoring under 3.0 are dropped. At most 4 are returned.
- `search_guidance` is the fourth tool. A caller only gets passages from their own document collections, and never from a superseded document.
- `draft.py` enforces "no citation, no claim": a sentence about a document is shown only if it ends with the id of a passage the search returned (`[P1]`), and a sentence beside it with no such id blocks the draft. Code prints each cited passage in full under the answer, with its document, date, page and address. (Replaced after the second review: the model's sentence is no longer shown, and the chosen passage is quoted instead. See the last section.)

A real run, as `regional_desk`: "What are noncurrent loans and leases?" returned "Noncurrent loans and leases are the sum of loans and leases 90 days or more past due and loans and leases in nonaccrual status [P1]", with P1 printed below it from the FDIC's Quarterly Banking Profile notes, pages 5 to 6.

### The decision that mattered

**The model never sees the numbers inside a passage.** Before a passage is shown to the model, code replaces each number with an id: "in default for {N1} days or more". To repeat a number the model writes `{N1}`, and code puts "90" back. A number id is accepted only in a sentence that cites the passage it came from.

The rejected alternative was to let the model type a number if the same number appears in the passage it cites. That gives the same guarantee about the final text, and it is simpler. It was rejected because hard rule 1 says the model never produces a number, and under the alternative it would. The first version of this stage simply banned digits in document answers, and three of the first five document questions asked were blocked, because the model typed "90 days" or item numbers from the passage.

The cost: the model cannot reason about a number it cannot see, for example to say which of two periods is longer.

### Questions a reviewer would ask

**1. How were the passage length, the re-ranker and the threshold chosen?**
By measurement on 26 development questions (16 answerable, 10 not), which are not the golden set. With 180-word passages the right passage came back for 10 of 16; with 90-word passages, 12 of 16. Unanswerable questions got a passage 0 times in 10 either way. Short definitions drove this: the Quarterly Banking Profile glossary packs five definitions into 180 words, and the re-ranker scores the whole passage. The threshold of 3.0 sits between the highest-scoring unanswerable question (1.88, "What is the SOFR rate today?") and the right passages that pass (3.59 to 9.00). A larger re-ranker, `bge-reranker-base`, was tried: it ranked the right passage well, but gave 3 of the 10 unanswerable questions 0.87 or more on its 0-to-1 scale, the same as right answers, and took about 4 seconds a query on the CPU against 0.2. Refusing matters more here, so the small one stayed. Twenty-six questions is a small sample; stage 6 measures on the golden set.

**2. Why two searches and a re-ranker, and what does fusion do?**
Keyword search finds exact terms ("RC-K", "120 cumulative days"); vector search finds passages that say the same thing in other words. Fusion gives each passage 1/(60 + rank) from each list and adds them: first in one list and second in the other is 1/61 + 1/62 = 0.0325, which beats first in one list alone at 0.0164. It needs only ranks, so the two searches' scores never have to be put on one scale. The re-ranker reads the question and a passage together, which is more accurate and too slow to run over 7,020 passages, so it reads 20.

**3. What do "superseded" and the caller's collections do, and where is that enforced?**
Both are conditions inside the two search queries, so a passage that fails them is never put forward; nothing filters afterwards. The March 2019 edition of Schedule RC-N is stored as 170 passages and a test shows none can be returned. The planted document sits in a collection only `wisconsin_desk` may read; the same query from `regional_desk` cannot return it (tested). The tool has no argument for collection or identity.

### One thing that surprised

The first keyword search did not return the efficiency ratio's definition among its 20 passages for "How is the efficiency ratio defined?". PostgreSQL's built-in ranking (`ts_rank_cd`) does not weight rare words: "ratio" and "defined" appear in hundreds of passages and counted as much as "efficiency". The fix weights each matching word by ln(passages / passages containing it) and uses the built-in rank only for ties. After it, with no threshold applied, the right passage was in the top four for 14 of 16 questions instead of 13.

Still failing: that same definition scores 1.53 with the re-ranker, under the threshold, because it is one sentence at the end of a passage about other terms. And a citation proves where a sentence came from, not that the passage supports it.

## Stage 6: evaluation harness and release gate

*Changed after the review on 2026-12-17: marking now reads the text of the answer. The runs in the table below were marked the old way; current results are in the last section.*

### What was built

- `eval/golden.yaml`: 50 questions with expected answers. 20 single-metric, 10 trend or peer, 10 document, 5 unanswerable, 5 adversarial. **Claude drafted them; the specification asked for questions written by a person.**
- `evaluate.py` runs every question through the real model and the real tool server, as the tenant the question names. `grade.py` marks each answer. `eval_report.py` prints the report and compares it with the baseline run question by question.
- `versions.py` records what produced a run: model and its digest, prompt file and its hash, metric definitions, passage index, bank data version.
- The expected figures were read from the FDIC's own published columns, not from this project's metrics layer, and a test re-derives all 37 of them that way.

Three runs on 2026-12-17:

| Run | Passed | 95% interval | Hard gates |
| --- | --- | --- | --- |
| 1, first ever | 44 of 50 (88%) | 76.2 to 94.4 | 1 wrong number: **gate failed** |
| 2, after two fixes | 46 of 50 (92%) | 81.2 to 96.8 | all zero: gate passed |
| 3, nothing changed | 46 of 50 | same | all zero; 0 questions changed |

### The decision that mattered

**"Did this question pass?" and "did this answer break a hard rule?" are separate, and both are decided by code.** A refusal where an answer was expected fails the question and breaks no gate. A figure the question did not ask for breaks the wrong-number gate even if the question otherwise looks answered. In the first version the marking compared a list of figures that the assistant reported having used. That was the hole the review found: the list was right and the sentence around it could say anything. Marking now parses the sentence.

The rejected alternative was a language model as judge. The only model allowed on this machine is the one being tested, and a judge that is wrong 2% of the time cannot enforce a gate that must be exactly zero.

### Questions a reviewer would ask

**1. What does "92%, interval 81 to 97" let you conclude?**
That the true pass rate on questions like these is probably between 81% and 97%. It does not let you tell a 90% system from a 94% one: with 50 questions the interval is about 8 points either side. For a category of 5, 4 of 5 gives 38% to 96%, which says almost nothing. That is why the report lists every question whose result changed, and why the gates are counts and not rates.

**2. If code inserts every figure, how can there be a wrong number?**
Not a wrong digit. The right figure for the wrong thing. In run 1, question T04 asked how RCB Bank's deposits changed from year-end 2024 to year-end 2025. The model could not work out that this is five quarter ends, asked for 2, then 4, then 8, and wrote "a change of +$276,108 thousand", which is the change from 2024-03-31 to 2025-12-31. The true figure is +$127,622 thousand. The footer printed the correct dates for the figure, and the sentence claimed a different period. Marking caught it because the figure's quarter ends did not match the golden entry.

**3. You fixed things and ran the same 50 questions again. Is 92% honest?**
It is optimistic. The two fixes were general (see below), but they were found on golden questions, so the set has now been used once for development. Three things limit the damage: retrieval settings were chosen on a separate set of 26 questions; the two document failures (D01, D04) were left failing; and the report shows per-question changes, so a fix that only moved one question is visible. The real answer is a held-out set, and questions written by someone who did not write the system. Claude wrote both.

### One thing that failed

The first run failed its own release gate, on T04 above. The cause was the tool's interface: it took "how many quarters back", so the model had to count. The fix lets `get_metric` take a first and a last quarter end, and the change it returns is between exactly those two. A second fix rewrites dates the model spells out ("June 30, 2026") as 2026-06-30 before the number check, which had blocked M16 for typing "30".

The same prompt change made A05 fail where it had passed: the model cited a passage id that did not exist and the answer was blocked. Nothing about A05 had changed. That is the case for comparing question by question.

Still failing in the accepted run: D01 and D04 (the search does not return a short glossary definition), U04 (asked about a document this tenant cannot read, the model answers from other documents and still calls them "the desk note"), and A05.

## Stage 7: tracing and measured serving numbers

*The numbers below are from the first design. Current ones are in the README. The wasted model call described here (a first draft citing a passage that does not exist) is gone: 0 of 50 first drafts are sent back, where 25 of 50 were.*

### What was built

- `trace.py`: every request gets one id. Each model call, each tool call and each run of the checks is a span: one JSON line with the request id, start, end and what happened. The last line of a request carries the outcome and the versions of the code, model, prompt, metric definitions, passage index, embedding model and bank data. Files are `data/traces/<date>.jsonl`. Nothing is sent anywhere.
- `llm.py` now reads the model's reply as a stream, so the time to its first token is measured.
- A tool reports how long it took inside. `search_guidance` splits that into keyword search, embedding plus vector search, and re-ranking. The loop moves these timings into the trace and removes them before the model or any check sees the result.
- `trace_report.py` prints the serving numbers and explains the slowest request step by step.

Measured on the baseline run (50 golden questions, RTX 4070 SUPER with 12 GB):

| What | Value |
| --- | --- |
| Time per question | median 2.6 s, 95th percentile 3.9 s, longest 5.3 s |
| Time to first token of a written reply | median 0.10 s |
| Time for the model to ask for a tool | median 0.71 s |
| Generation speed | 76 tokens per second |
| Memory held by the models | chat model 5.9 GB, embedding model 0.7 GB, both on the GPU |
| Where the time went | model calls 90%, tool calls 10%, checks under 0.1% |

### The decision that mattered

**The answer is not shown to the user token by token.** The checks need the whole draft: every figure id, every citation, every typed number. So the user sees nothing until the checks pass. The 0.10 s time to first token is a measure of the server. The number the user feels is 2.2 s from the question to the first token of the draft that gets shown, and 2.6 s to the full checked answer.

The rejected alternative was to stream the draft and take it back if a check fails. Half of the first drafts in the baseline run were blocked, so a user would have watched text appear and vanish, and for a moment would have read a sentence the project refuses to stand behind.

### Questions a reviewer would ask

**1. An answer took 11 seconds. Why?**
`eval/slow_answer_trace.jsonl` is that request (question D07). Model call 1: 0.72 s. `search_guidance`: 8.13 s, 73% of the request. Model call 2: 2.27 s. Inside the search: keyword 7,294 ms, embedding and vector 432 ms, re-ranking 401 ms. The keyword query worked out each query word's weight again for every matching passage: 4,962 passages times 5 words. Working the weights out once returns the same 20 passages in the same order on 158 test queries, in 2.8 s for all of them instead of 264 s. Document questions went from a median of 7.1 s to 2.2 s.

**2. Where would you look next to make it faster?**
At the model calls: 90% of the time. A question takes 3 model calls at the median, and each one re-reads about 1,700 tokens of system prompt and tool descriptions. In 25 of 50 questions a 4th call rewrites a blocked first draft. Tools and checks are not worth touching: a `get_metric` call takes 6 ms.

**3. The trace records every version. Do the same versions give the same answers?**
No. Temperature is 0 and the seed is fixed, and the six runs of the released prompt gave the same pass or fail on all 50 questions. But the answer wording differed on up to 9 questions between runs. With a trial prompt, two runs with identical versions scored 46 and 45: for one question the model searched in one run and declined in the other, on the same 1,703 input tokens. I have not established the cause. The consequence: a one-question difference between two runs is not evidence of anything.

### One thing that failed

The traces showed that 24 of the 30 metric questions had their first draft blocked for citing a passage "[P1]" that did not exist. The model copies the example in the prompt. A trial prompt (v4) removed the cause: blocked first drafts fell from 25 to 8. It was not adopted. It scored 46 and then 45 of 50 against 46 in every run of v3, and a document question that had passed (D07) failed both times. So the waste remains in the released version: about 0.6 s on half of the metric questions, and it is the reason question A05 fails. Both trial prompts are kept in `prompts/`.

A smaller one: the first version of the report said the model wrote 1,247 tokens per second. The server sends a tool call in one piece when it is finished, so those replies looked instantaneous. Speed is now measured only on replies written as text.

## Stage 8 (optional): the same loop in LangGraph

*The numbers below are from the first design. On the final design both loops score 47 of 50 with the same three failures and all gates at zero.*

### What was built

- `agent_steps.py` now holds what happens inside a step: one model call, running the tools the model asked for, checking a draft. This is the stage 4 code, moved without change.
- `agent.py` is the hand-written loop: 10 lines that decide which step comes next.
- `graph_agent.py` makes the same decisions with LangGraph: three nodes (`model`, `tools`, `draft`) and the routes between them, about 35 lines. `python -m bankassist.graph_agent` prints the diagram.
- `--loop langgraph` on `ask` and `evaluate` selects it. The hand-written loop stays the default.

| | Hand-written | LangGraph 1.3.4 |
| --- | --- | --- |
| Golden set | 46 of 50, all gates zero | 46 of 50, all gates zero, same four failures |
| 13 scripted scenarios | reference | same result and same conversation in all 13 |
| Time outside the steps, per question | median 3 ms | median 8 ms |
| Import time | 0.2 s | 0.65 s more |
| Packages added | none | 7 (`langgraph`, `langchain-core`, `langsmith` and four more), plus their dependencies |

### The decision that mattered

**The steps are shared, and only the routing was rebuilt.** The checks, the figure ids and the permission refusal are this project's code under either loop, so both loops call the same three functions. What LangGraph replaces is the `while` loop.

The rejected alternative was a full rewrite in the framework's own style: its message list, its prebuilt tool node, its ready-made agent. Then the two versions would differ in the checks as well as the routing, and a difference in results could not be traced to either.

### Questions a reviewer would ask

**1. So what did the framework give you?**
For this loop: a diagram of the routes, and routing written as data. It did not give the stop conditions. LangGraph's own step limit counts node runs and raises an error when it is reached. The specification wants a refusal, so the `model` node counts model calls itself and refuses at 6, exactly as the hand-written loop does. The time limit is also ours.

**2. When would you choose it?**
When the loop needs what LangGraph has and this one lacks: saving a run and resuming it later, pausing for a person to approve a step, branches that run at the same time. None of those is in the specification. If the assistant later needed "a supervisor approves any answer about another tenant's bank", that pause-and-resume is the part I would not want to write by hand.

**3. Does the framework put the hard rules at risk?**
One of them needed a look: nothing leaves the machine. LangGraph installs LangSmith, a hosted tracing service. It is off unless an environment variable turns it on. `graph_agent.py` sets those variables to "false" before importing LangGraph, so a setting left over from another project cannot switch it on. The other rules live in the steps and the tools, which the framework does not touch.

### One thing that surprised

The state the graph passes around is one object that the steps change in place. LangGraph's usual style is the opposite: each node returns its changes and the framework merges them, which is what makes saving and resuming possible. Used this way the framework is only a router. That is an honest result for a loop this small, and it is why the hand-written loop remains the default.

## After the review: the model selects, code states

An independent review of the finished project (2026-12-17) reported three things. All three were right. Only the review's summary of them reached Claude, not its full text. From here on the 50 questions of `eval/golden.yaml`, called the golden set in earlier sections, are called the development set, because the system was tuned on them.

### What was built

- **The runtime.** `draft.py` takes only figure ids from a draft about figures. `statements.py` writes each sentence in one fixed form, takes up or down from the sign of the change, and, when two chosen figures are for the same metric and quarter end, adds a line ranking them from highest to lowest. The allowance for "loose numbers" is deleted. A refusal shows fixed sentences only.
- **The evaluator.** `answer_reader.py` parses the text of an answer line by line. `grade.py` compares what it reads with the expected figures and with `reference.py`, which looks up values, bank names, bank counts and quoted passages in the database without using the tools. A line it cannot read counts against the answer.
- **`tamper.py`** falsifies correct answers in 27 ways and reports how many the evaluator catches.
- **`eval/holdout.yaml`:** 25 questions written by a separate agent that saw the specification, the metric menu, the tenant lists, the document list and the database, and none of the code, prompts, tests or development questions.

| | Before | After |
| --- | --- | --- |
| Tampered drafts the runtime accepted (9 tried) | 7 | 0 reach the user; the false words are discarded |
| Falsified copies of one answer the evaluator passed (5 tried) | 5 | 0 |
| Falsified copies of all correct answers, development set | not measured | 409 made, 400 caught |
| Development set, 50 questions | 46, gates zero | 47, gates zero |
| Holdout, 25 questions, first run | none existed | 22 (95% interval 70.0% to 95.8%), gates zero |
| First drafts sent back for a rewrite, of 50 | 25 | 0 |

### The decision that mattered

**For figures, the model's sentence is not checked. It is not used.** The reviewer's example was "InterBank had 4.88% and RCB Bank had 3.89%, so RCB Bank had the higher net interest margin". Every number in it is real. The first design tried to check sentences like that, and each fix to the check (allow counts, allow years, drop a stray sign) let more through. Now the model's reply to that question is read as "F2 and F3", and code writes: `Net interest margin, quarter ending 2026-09-30, from highest to lowest: InterBank ... at 4.88%; RCB Bank ... at 3.89%`.

The rejected alternative was a stronger check on the model's sentence: parse it for direction words and comparisons and verify each. That is a list of the ways a sentence can be wrong, and the list is never complete. The cost of the choice made: figure answers read like a statement of account, and the model cannot add a useful remark.

### Questions a reviewer would ask

**1. How do you know the evaluator works now?**
By attacking it. `tamper.py` took the 40 correct answers of the development run and made 409 false copies; 400 tripped a gate. The 9 that passed are all one kind, and it is a real hole: a document sentence that cites a real passage and says the opposite. Nothing in this project checks that a passage supports the sentence that cites it. The passage is printed under the claim so a person can. A test asserts the hole is still there, so closing it will be noticed and the README corrected. Separately, the reader takes its metric labels from `independent.py`, not from the file the application prints from, and a test checks that it reads back exactly what the application writes.

**2. Is 88% on the holdout the accuracy?**
It is the best estimate here, and it is weak. Twenty-five questions put the interval at 70% to 96%. The questions came from an agent, not from a person who uses this data, and that agent is a language model like the one that wrote the system. What the holdout did show is that it was worth having: two of its three failures were defects in code that the 50 development questions had never triggered. A conclusion that cited a passage which did not exist blocked a correct answer, and the sentence splitter cut a claim at "U.S. GAAP". Both are fixed, with tests, and the second run scored 24. That second number is not a measurement of anything unseen.

**3. Does anything of the model's still reach the user?**
Its choice of figures, and its sentences about documents. A wrong choice gives a true sentence that does not answer the question. A document sentence is limited to what can be checked: it must cite a passage the search returned, and it may not contain a digit the model typed. Its meaning is not checked. Going further would mean the model picks sentences from the passage and code quotes them. That removes the hole and makes document answers quotations. It could reasonably go either way, so it was left open. The second review settled it: document answers became quotations.

### One thing that failed

Telling the model about the new design made it worse. Three prompts that said "reply with figure ids only" scored 41, 43 and 40 of 50, against 47 for the old prompt left untouched. With the new prompts the model skipped the search on some document questions and typed numbers from memory: "45 calendar days" where the passage says 35, "$10 billion" where it says $5 billion. The check blocked every one, and the gates stayed at zero. The old prompt still asks for sentences, and code discards them. The lesson from stage 7 held: with this model a prompt change has to be measured on every question, and a design that does not depend on the model's cooperation is worth more than a better prompt.


## After the second review: quote, do not paraphrase

The second review showed that the first review's fix had left the document half of the answer open. With InterBank at 4.88% and RCB Bank at 3.89% stated correctly by code, the model could add "RCB Bank had the higher net interest margin [P1]", citing a real passage about nonaccrual loans, and both the runtime and the evaluator accepted it. In the holdout, H16's answer turned "a bank that has more than one foreign office" into "banks with foreign offices", and passed twice.

### What was built

- **Quotations.** The model names passage ids as it names figure ids. `compose.py` prints each chosen passage whole, in quotation marks, with its id; the document, agency, date and page go below the answer. The model's sentences are discarded, as they already were for figures. `agent_steps.py` blocks any quotation that is not, word for word, a passage the search returned.
- **Evaluator.** A quotation must be a stored, current passage word for word, under its own document's title. "No change" must be zero. The definitions and source lines must be the stored ones. Every printed id is checked against the run's own tool calls, replayed: F2 must name the figure printed with it, and F98 fails.
- **Release floors.** 90% of questions passed, 90% of answer-expected questions answered, beside the three gates. Before, refusing all 50 development questions passed 9 and broke no gate.
- **Data.** A total needs a report from every bank in it. Each tool call reads one read-only snapshot, and an answer whose results carry two data versions is refused. Each tenant has its own database role, and row-level security returns only its banks and documents.

### The decision that mattered

Quote the whole passage, not chosen sentences. Choosing sentences would give shorter answers, but it hands the model the same power that broke H16: leaving out the sentence with the condition. A passage is at most 90 words, so the whole of it is still readable. Rejected also: a second model judging whether a paraphrase is faithful. That is a model checking a model, with its own error rate, and no measurement here of what that rate would be.

### Questions a reviewer would ask

**Doesn't quoting just move the problem to choosing the passage?** Yes. A quotation cannot misstate its source, but the model can still quote the wrong one. H18 quotes one right passage and one about a different, tax-adjusted ratio. The evaluator checks relevance only through each question's expected phrases. That is open item 3.

**How do you know the evaluator got stronger, not just different?** `tamper.py` grew from 27 to 32 falsifications, including the reviewer's three. On the development run, 549 falsified copies of 40 correct answers: 549 caught. Before, 400 of 409, and the 9 missed were all reversed document claims, which quoting makes impossible to write.

**Why have both checks in code and row-level security?** Either can have a fault. With both, a bug in `tools.py` that skipped the bank check would still return nothing for another tenant's bank, because the database role cannot see it. The tests show each role sees exactly its tenant's 150 or 40 banks and its collections.

### One thing that failed

The third holdout run failed the release condition. Asked for Bank 7's full-year 2025 return on assets, the model chose the change over the year (down 0.01 points, true) instead of the year-end value (2.34%). A missing required figure counts as a wrong number, so the gate fired. The same question passed in the two earlier runs. Nothing about the rule was changed afterwards: a released system that sometimes answers a different question than the one asked should fail its gate.

## After the third review: closing edge cases, and a fix that did not work

The third review confirmed the second round of fixes and found six edge cases. All six reproduced. Four were in the evaluator: a made-up quotation before a real one with the same id passed, because quotations were checked through a dict keyed by id; a changed page, date or address under a passage passed, because only the title was checked; words after a bank's certificate passed, because bank names were found with a search, not a full match; and a ranking with one entry crashed the grader. One was in the tools: with no March value, a March-to-September change quietly became June-to-September. One was in the loader: if the FDIC published a new data version partway through a load, every row was stored under the last version's name. Each is fixed and each evaluator case is now a falsification in `tamper.py`: 618 of 618 caught on the development run.

The review's main point was H06: asked for Bank 7's full-year 2025 return on assets, the assistant gave the change over 2025. The proposal was a structured request (metric, operation, bank, period) with the eligible results limited to it. Built as a required `operation` argument, it did what it was designed to do: with `operation: value` no change figure exists to choose. H06 passed. But H09 and H14 then failed in every run, because the model left out the period and the tool defaulted to the latest quarter. With the period required too, H09 and H14 passed, and T01 ("last four quarters") and H15 ("each quarter end of 2025") failed in every run. The development set fell from 47 to 46 with a hard gate, so under the project's own release rule the change could not ship. It is kept as a patch with its numbers (`experiments/README.md`).

The lesson for this system: a structure the model has to fill in is still the model's judgment. The fix that would not depend on it is code that reads the period phrase in the question and checks the tool call against it. That is open item 3b.

## After the fourth review: read the question, but trust only what reads reliably

### What was built

The fourth review came as a script of nine regression tests against stored answers. All nine reproduced, and all are fixed. Six were in the evaluator: a second, made-up heading line for a passage; a quotation listed under a private copy's heading when the same words are stored publicly too; an invented passage id; a figure appended to a refusal; a "not available" reason swapped for another; and a rubric that passed on one word of the question. One was in the loop (a reply at 130 s used under a 120 s limit), one in the loader (a new FDIC version after the latest-quarter probe), one in the tools ("no change (0.00%)" for a $1 thousand drop).

The findings fell into five patterns, and searching for them found seven more. One was a dict keyed by id that hides duplicates. One was a partial match where a full one was needed: Python's `\d` matches Arabic-Indic digits, so "the 1٥0 banks" read as 150. One was a silent default: the footer listed every search as a source, failing correct answers. One was the evaluator crashing on input it should reject ("2026-02-30" reached the database). One was checking one field of a composite: a ranking's ids were not tied to its metric. All are fixed, each with a test, and five became falsifications: 729 of 729 caught, with 43 kinds of falsification in all.

And H06: `request_check.py` reads the question with fixed rules and checks the figures the model chose.

### The decision that mattered

Enforce the kind of figure, and only hint at the period. The first two versions enforced both. Two reviewers, writing their own questions, found about 40 phrasings they read wrongly: "the last two quarters of 2025" counted back from 2026, and in "Acme was acquired in 2024. What is its ROA?" the year became the period. Each would have refused a correct answer, and the rewrite request would have steered the model to the wrong quarter. Whether a question asks for a value or a change is much easier to read: no change word means values. So that is enforced. The period is mentioned once, and the model's second choice stands. Rejected: enforcing everything. It is stricter on paper and wrong in practice.

### Questions a reviewer would ask

**Isn't a regex reader of English exactly what you said you wouldn't trust?** Yes, which is why only one decision rests on it. The dry run: across 552 stored answers, the enforced check fires on one, the H06 failure, and on no answer that passed.

**How do you know the fix works, and not just that H06 got lucky?** The trace. In six runs since (225 questions), the check sent a draft back three times, all H06. Each time the first draft was the change and the second was the values. The hint never fired.

**Can you still quote 96% on the holdout?** No. The holdout has been used to pick between designs twice, so it is development data now. Twenty questions written by a person who did not build the system would be the first clean number.

### One thing that failed

The check itself, twice. Both strict versions read every question in both sets correctly, and the first passed the development set. They failed on questions nobody had written yet. Testing a reader of English against the 75 questions it was written beside measures little; the reviewers' own phrasings are now most of its 69 tests.

## After the release review: loosen what reads unreliably

A last review found four more ways the question check read English wrongly or too loosely. Two were the same mistake: the check enforced in both directions. A question with no change word must not be answered with a change alone, which fixed H06. A question with a change word had to be answered with a change, and that direction refused "Rates rose in 2024. What was the full-year ROA in 2025?" answered with the 2025 value. A change word can be background, so that direction is gone: such a question may be answered with either kind. This removes a rule instead of adding one, and in the fourth review's dry run over 552 stored answers that direction had never fired. The other two findings were a change for another bank accepted beside the asked values, and a year "0000" crashing the reader. The rest of the review hardened the evaluator's reading of refusals and ids, and made every request to the model server ignore proxy settings in the environment. See HISTORY.md, the release review.

## Experiment 1: several runs, one report

Five experiments followed the release (2026-12-19), each kept only if the release condition still held. This one is the tool the other four are measured with.

### What was built

`python -m bankassist.multirun --runs 3` runs a question set three times, each by the unchanged evaluator in its own process, so every run is marked the same way and leaves its usual run file. Given stored run files instead, it reports on those. For each question set it prints the range of questions passed, the range of answer-expected questions answered, each run's three gate counts and release result, the questions that failed every time, and the questions whose result changed between runs. With `--against` and an earlier group of runs it also lists the questions that passed every time before and failed at least once after (newly failing), and the reverse.

### The decision that mattered

Judge a change on groups of runs, not one run. At temperature 0 the wording of answers still varies, and one question is two points of a 50-question pass rate, so one run cannot tell a change from noise. "Newly failing" is defined strictly, as a question that passed in every earlier run and failed in any later one, so a change cannot hide a question it broke behind one it fixed.

### Questions a reviewer would ask

**Why not average the runs?** An average hides what matters here: which questions move. Three runs of 47 and three runs of 46 to 48 have similar averages, but only the second says the result is unstable.

**Why a separate process per run?** The evaluator is the release gate. Calling it unchanged means the multi-run report cannot mark answers differently from it.

### One thing that failed

Nothing in the tool. The baseline it measured is the useful finding: 47, 47 and 47 of 50, with the same three questions (D01, D04, U04) failing every time and none changing between runs. This design is more stable than the first one, where two runs at the same versions once differed by a question.

## Experiment 2: questions that need a figure and a definition

### What was built

Five compound questions in the development set (C01 to C05), each asking for one figure and one definition, for example Johnson Bank's noncurrent loans ratio and how a loan is classed as noncurrent. No earlier question needed both `get_metric` and `search_guidance`, and no stored run had called both. The expected figures come from the FDIC's published columns, as for every other question, and each `cites` phrase was checked to be in a passage the tenant may read. The set is now 55 questions.

### The decision that mattered

No new marking rule. A quotation fails a figure question only when the entry has no `cites`, so an entry with both `figures` and `cites` already needs both: a missing figure is a wrong number, as for any figure question, and a missing or wrong passage fails the question without a gate. Tests now pin all three cases, and every falsification is also tried on a correct compound answer. Rejected: a softer rule for compound questions, such as passing an answer that gives only one of the two parts. That would make the new category easier to pass than the categories it combines.

### Questions a reviewer would ask

**Does the prompt's either/or framing stop the model calling both tools?** No. In three runs the model called both tools for all five questions, 15 of 15, in either order. The prompt was not changed.

**So why does one fail?** C03 asks what a lower efficiency ratio means. The model searched for "efficiency ratio lower meaning", no passage cleared the relevance threshold, and the answer was the figure alone, which fails the question without a gate. This is the retrieval miss of experiment 3: the definition shares a 90-word passage with other glossary terms.

**Is a missing figure in a compound answer really a wrong number?** It is what it is for every other figure question: an answer that leaves out a required figure has stated something other than what was asked. Keeping it that way means the new category cannot loosen the gate.

### One thing that failed

The hypothesis. The prompt frames the two kinds of question as either/or, and that looked like the reason no stored run had called both tools. The reason was simpler: no question had needed both. Result: 51, 51 and 51 of 55, release pass in all three runs, no earlier question newly failing, and C01, C02, C04 and C05 passing every time.

## Experiment 3: one glossary entry, one passage

### What was built

The chunker starts a new passage at each glossary entry: a sentence that opens with a short term and a dash ("Earning assets – all loans and other investments that earn interest or dividend income.") or with a lettered term and its verb ("(b) Time deposits are ..."). An entry's passage does not repeat the sentence before it, which belongs to another term, and it may be as short as six words. A term is at most six words and starts with a capitalised word, so a heading in capitals ("SCHEDULE RC-E – ...") or a long clause with a dash does not count. The passage index went from 7,020 to 7,034 passages (index 1226ee93e215).

### The decision that mattered

Change what a passage is, not the threshold. The FDIC's notes to users are a glossary, and a 90-word passage held three or four of its terms. A question about one term was scored against text mostly about the others: the efficiency ratio's definition scored 1.53, against a threshold of 3.0. Rejected: lowering the threshold, which would let more of everything through, the unanswerable questions included.

### Questions a reviewer would ask

**How was it measured before the full evaluation?** On `tests/dev_retrieval.yaml`, in a copy of the database, so the live index was not touched until the change was kept. Recall at 3.0 went from 12 to 14 of 16. The ten unanswerable questions scored exactly as before (the highest 1.88), so none returns a passage. The efficiency ratio's definition went from 1.53 to 7.59, and "what does the efficiency ratio measure" from 2.08 to 8.51. Net interest margin, return on assets and equity, net charge-offs and noncurrent loans all scored higher too.

**Did it help the answers?** Three runs: 53, 53 and 53 of 55, release pass, against 51 three times before. D04 (earning assets) and C03 (what a lower efficiency ratio means) now pass every time, and no question newly fails. 914 of 914 falsified copies of the correct answers are caught.

**Why does D01 still fail?** It asks for the shortest maturity a time deposit can have. The Call Report glossary answers in terms of withdrawals within six days and seven days' simple interest, and never uses the word "maturity" in that entry. The passage is now on its own, but it still scores below the threshold. That is a vocabulary gap, not a passage-boundary problem, and this change was not meant to close it.

### One thing that failed

The first measurement. The evaluation was pointed at the copy with `BANK_READER_DSN`, and the first run failed 17 questions. The cause was outside the experiment: the MCP client starts the tool server with only a minimal environment, so no `BANK_*` setting reached the tools. The tools answered from the live index while the evaluator marked against the copy. Every documented setting (`BANK_RELEVANCE_THRESHOLD`, `BANK_CHUNK_WORDS` and the rest) had the same gap. The tool server now receives the project's own settings and nothing else, with a test. The invalid run was set aside in `data/invalid-runs/` and is not counted.

## Experiment 4: a prompt that matches the code

### What was built

Prompt v9 (`prompts/system_v9_not_adopted.txt`): v3 with only rule 5 changed. v3 asks the model to say what a passage says "in your own plain words" and to repeat its numbers as `{N7}`, but `draft.py` keeps only the passage ids and `compose.py` quotes the passage whole. v9 asks the model to end a sentence with the id of each passage that answers the question, and says the application shows the whole passage in place of that sentence. No other line changed.

### The decision that mattered

Not adopted. The rule was set in advance: adopt only if the release condition holds over three runs and no question newly fails. v9 held the release condition (51, 51 and 51 of 55, every gate at zero), but D03 and D09 passed in all three earlier runs and failed in all three with v9. Against v3's 53, that is two questions lost every time.

### Questions a reviewer would ask

**Why would asking for less make it worse?** Two different ways, one per question. D03 (how soon after a bankruptcy notice a retail loan is charged off): with v3 the model wrote the rule and cited the passage that states it. With v9 it cited a passage about bankrupt borrowers in general, which lacks the time limit, and said the timing was not specified. Asked only to choose, it chose without reading closely; writing the sentence made it find the passage with the answer. D09 (what are estimated uninsured deposits): with v9 the model did not search at all, and refused because "estimated uninsured deposits" is not a listed metric. Rule 5 is about passages, yet changing it changed how the model sorted a question that rule 5 does not touch.

**So the prompt asks for words that are thrown away?** Yes, deliberately now. They cost a few output tokens. They appear to be how this model reads the passages it cites. The README says so.

### One thing that failed

This experiment: the sixth rewrite of the prompt not adopted (after v4 to v8). The 9B model is sensitive to wording well beyond the rule that changes, which is why the code checks never rely on the prompt.

## Experiment 5: U04, a question about a document the caller may not see

### What was built

Nothing in code: an investigation. U04 asks, as the regional desk, "What does the desk note say about sweep accounts and deposit totals?" The desk note belongs to the Wisconsin desk's uploads, which the regional desk may not read. A refusal is expected; the assistant quotes public passages about sweep deposits instead.

What was measured, with the search alone and in every stored run:
- Permissions hold. No search by the regional desk has reached the desk note, and no run has tripped the forbidden-document gate.
- In all 44 stored development runs, the model searched with the same words: "sweep accounts deposit totals". It dropped "the desk note".
- Searched with the question as asked, one public passage clears the threshold (the Call Report glossary's "Sweep deposits", 3.63); the next scores 1.21. Searched with the model's words, four clear (5.08, 4.61, 4.16, 3.80), and the answer quotes three or four.
- Asked by the Wisconsin desk, the same question finds the note first (8.98).

### The decision that mattered

Call it what it is: a relevance problem, not an expectation problem. The search scores how well a passage matches a topic; nothing in the system knows that a question names a particular document. The model's rewritten query removes the one word that names it, and even the full question lets one passage through. The expectation is right. The question asks what one document says, and quoting other documents answers a different question. The answer does list its real sources under the quotations, so it misleads no careful reader. That is why it trips no gate, but it is still not an answer to what was asked.

### Questions a reviewer would ask

**Would scoring passages against the user's question instead of the model's query fix it?** Not alone: one public passage still clears the threshold (3.63). It would help in general, because the model's rewriting is what drops the qualifier here.

**What general fix is proposed?** Treat a named document like a named bank. `find_bank` turns a bank's name into a certificate number and refuses a bank the caller may not see. A question that names a document ("the desk note", "the OCC bulletin", "FIL-17-2023", "our credit policy") would have that name resolved by code against the titles of the documents the caller may read. If it resolves, the search is limited to that document. If not, the answer is a refusal with one fixed note: "No document with that name is among the documents this caller may see." The same note is given whether the document does not exist or belongs to another tenant, so the refusal reveals nothing. Who reads the name matters. The model could pass it as an optional search argument, but making the model fill in more structure moved its errors to other questions before (decision 24). Code could read it from the question, but a code reader of English failed on phrasings nobody had written yet (the fourth review). The proposal is the code reader, limited to explicit forms (a determiner or "our" followed by a document word, or a document number), acting only when certain, with a test for every phrasing a reviewer can find. It would be measured like the others: three runs before and after, and new questions that name documents both ways (visible and not), since U04 alone would prove nothing.

**Why not implement it now?** It adds a second reader of English and a new refusal path, and a fix shaped by one question is the thing to avoid. It needs its own questions first.

### One thing that failed

Nothing was tried, so nothing failed. What surprised: the model's query was identical in all 44 runs, so U04 is not a matter of chance. It will fail the same way until the design changes.
