# Walkthrough

One section per stage. Each is written so the owner can explain the stage without the code open.

## Stage 1: the loader

### What was built

A command, `python -m bankassist.load`, that copies a fixed slice of public FDIC data into PostgreSQL.

1. It asks the institutions endpoint for active banks in Wisconsin or Oklahoma with total assets under $10 billion. The API returned 313 (150 WI, 163 OK). The two states have 319 active banks, so the asset filter removed 6.
2. It asks the financials endpoint for the latest report date (2026-09-30) and works out the 12 quarter ends back to 2023-12-31.
3. It asks for the financial rows of those 313 banks for those 12 dates, 50 banks per request. The API returned 3,756 rows, which is 313 x 12: every bank has every quarter.
4. It writes both sets into two tables and compares `count(*)` in each with the API's own count.

Five small files do this. `fdic_client.py` is the only one that touches the network: it waits one second between requests, retries, and saves each raw response to `data/raw/`. `fetch.py` holds the scope. `store.py` holds the SQL. `fields.py` lists the 26 financial and 7 institution fields by their exact FDIC names. `load.py` runs the steps and prints the comparison.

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
