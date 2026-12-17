# Walkthrough

One section per stage. Each is written so the owner can explain the stage without the code open.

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

### Three questions a senior engineer would ask

**1. "Row counts match the API." What does that check prove, and what does it not?**
Every API response carries `meta.total`, the API's count of rows matching the filter. The fetch code keeps paging until it holds that many rows and raises an error otherwise. After the commit, the loader compares `count(*)` with the sum of those totals: 313 against 313, 3,756 against 3,756. That proves no row was lost in paging or in storage. It does not prove any value is right, which is what stage 2's check against the FDIC's published ratios is for. It also compares against the same responses that were loaded, so it would not notice if the FDIC changed its data after the fetch. The `load_state` table records which FDIC data version is loaded (`risview_20261119164126`) so that is at least visible.

**2. What happens if a load fails halfway, or the API is down?**
The deletes and inserts are one transaction, so a failure rolls all of it back. A test forces a failure (a financial row for a bank that is not in the institutions list, which breaks the foreign key) and checks the earlier 2 banks and 4 rows are still there. The load uses `DELETE`, not `TRUNCATE`, because `TRUNCATE` locks the table against readers until commit, while `DELETE` lets other connections keep reading the old rows. If the API fails, the client retries on HTTP 429, 500, 502, 503, 504 and on connection errors, up to 5 tries with waits of 2, 4, 8 and 16 seconds. Other 4xx responses are not retried, because sending a bad filter again will not fix it. A response is cached only if it is HTTP 200 and parses as JSON.

**3. How is the cache keyed, and when does it give a wrong answer?**
The key is the SHA-256 of the endpoint and the sorted query parameters, shortened to 16 hex characters and used as the file name. There is no expiry. A cached response is used until the loader is run with `--refresh`. So after the FDIC publishes the next quarter, a plain re-run still loads 2026-09-30 as the latest. That is the intended trade: the first load sent 9 requests and took 12.9 seconds, the second sent 0 and took 3.5 seconds, and the saved files (2.1 MB) are the record of exactly what the API said.

### One thing that surprised

The same field, `REPDTE` (report date), comes back in two formats. The institutions endpoint returned `"09/30/2026"` and the financials endpoint returned `"20260930"`. The API's definition files give both the same title, "Report Date", and the same description. It was found by fetching two rows from each endpoint before writing any parsing code, and each format now has its own parser and a test.

A second surprise is about the machine, not the data: Docker is not installed here, so the Compose file is written and has not been run. The loader was verified against PostgreSQL 17.6 running directly on Windows. See PLAN.md for the decision this leaves open.

## Stage 2: the metrics layer

### What was built

Three things, each in one file.

- `metrics.yaml` is the menu: ten metrics, each with a label, a formula written as a numerator field, an optional denominator field and a multiplier, a unit, a number of decimals, a grain and the dimensions it may be sliced by. A `fields` section records each FDIC field once, with the FDIC's own title and description and a note on what was checked in the data. The `definition` of each metric is empty: the owner writes those.
- `metrics.py` reads that file and refuses it if anything is off: an unknown key, a field that is not loaded, a ratio without a denominator. It also gives the file a 12-character version (`c4e914efe90b` today) that changes when the file changes.
- `metric_query.py` takes a request (metric name, bank certificate numbers or a state, quarter ends), checks it, builds the one query shape there is, and computes the value from two totals: `multiply_by * sum(numerator) / sum(denominator)`, rounded half-up.

`show_metric.py` prints a metric from the command line for checking by hand. Example: `python -m bankassist.show_metric return_on_assets --cert 20296 --quarters 4` prints Johnson Bank's 1.07, 1.24, 1.30, 1.30.

### The decision that mattered

**Each ratio uses the FDIC's own numerator and denominator fields**, for example return on assets = `NETINCA` / `ASSET5` (annualized net income over average assets), exactly as the FDIC's definition file states its formula.

The rejected alternative was to compute those two inputs ourselves from the plain fields: annualize year-to-date net income (`NETINC`) and average the quarter-end assets. It reads better, and it gives different numbers, for two reasons found in the data:

- The FDIC annualizes third-quarter income by multiplying by 1.3333, not by 4/3. Ergo Bank's year-to-date net income at 2026-09-30 is 786; the FDIC's annualized figure is 1047.9738, and 786 x 4/3 is 1048. All 939 third-quarter rows with non-zero income differ this way.
- The FDIC's average (`ASSET5`) equals the plain average of quarter-end assets since the previous December in 3,430 of 3,443 rows. The other 13 belong to banks whose assets jumped. High Plains Bank went from 211,748 to 330,216 in one quarter, and the FDIC's average for that quarter is 343,321, above both. A merger with earlier quarters restated is the likely cause; the FDIC file does not say.

The cost of this choice is that six of these fields have a title and no description in the FDIC file. `tests/test_fdic_derivations_db.py` closes that gap by checking, on all 3,756 rows, what each one equals. This is a default, not a rule: with a source that published no such fields, computing them ourselves would be the only option.

### Three questions a senior engineer would ask

**1. How do you know the values are right?**
Three checks, from weakest to strongest scope. First, for six of the seven ratios the formula in `metrics.yaml` is asserted to be the numerator and denominator the FDIC file gives for its published ratio. Second, on all 3,756 rows the published ratio equals 100 x numerator / denominator to within 0.000000001. Return on equity is the exception: the FDIC file gives it no formula and publishes it rounded to 2 decimals, and `NETINCA / EQ5` reproduces it in every row with a largest gap of 0.004998. Third, `tests/hand_checked.yaml` holds all ten metrics for five banks, worked out from the raw API responses by a separate script, with the arithmetic written out. The limit: everything comes from one source. Nothing here checks the FDIC against a bank's own Call Report.

**2. Why total over total for a group? Show that it matters.**
Oklahoma's return on equity at 2026-09-30 is 1,313,576 / 8,913,629 = 14.74%. The plain average of the 163 banks' own ratios is 10.68%, because an average counts a $14 million bank as much as a $5.3 billion one. In the five-bank test group the gap is larger: 17.39% from totals against -30.23% from averaging, because one small bank (Bank of Vici) is at -206.51%.

**3. Could a caller get their own SQL into the query?**
No part of the SQL text comes from the request. The metric name is looked up among ten keys. Column names come from `metrics.yaml`, which is refused at load unless every field is in `fields.py`. Certificate numbers must be whole numbers, the state must be WI or OK, dates must be quarter ends, and all of them are passed as query parameters. The tests send `asset; DROP TABLE financials` as a metric name and as a formula field, and `WI' OR '1'='1` as a state; all three are refused before any query runs. The queries also run as `bank_reader`, which cannot write.

### One thing that failed

The first version reported the five-bank group's net charge-off rate as `-0.00`. The totals are -413.32 / 10,133,599, which is -0.0041%, and rounding that to 2 decimals keeps the minus sign. A reader would take `-0.00` for an error, so a rounded zero is now reported as `0.00`, with a test. Two related cases are handled on purpose: a bank with no loans (two trust companies, 24 rows) gets "not defined" for the two loan ratios where the FDIC publishes 0, and a negative rate (Johnson Bank, -0.05%) is kept, because it means recoveries exceeded charge-offs.

A smaller surprise: the API's own sum feature (`agg_sum_fields`) drops the fraction of each bank's value before adding. Its total for the five banks' annualized net income is 267,085 against our 267,086.66.
