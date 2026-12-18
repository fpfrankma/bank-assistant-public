"""Stage 1 command: fetch the in-scope data, store it, and check the counts.

Run with:  python -m bankassist.load            (uses cached responses)
           python -m bankassist.load --refresh  (asks the API again)
"""

from __future__ import annotations

import argparse
import sys

import psycopg

from bankassist import config, fetch, store
from bankassist.fdic_client import FdicClient


def run(refresh: bool = False) -> bool:
    client = FdicClient(
        config.FDIC_BASE_URL,
        config.CACHE_DIR,
        min_interval_s=config.MIN_SECONDS_BETWEEN_REQUESTS,
        max_tries=config.MAX_TRIES,
    )
    institutions = fetch.fetch_institutions(client, refresh)
    bank_count = len(institutions.rows)
    if not config.MIN_BANKS <= bank_count <= config.MAX_BANKS:
        print(f"Scope returned {bank_count} banks, outside {config.MIN_BANKS}-{config.MAX_BANKS}.")
        print("Nothing was stored. Adjust the scope in config.py.")
        return False

    latest, version = fetch.fetch_latest_report_date(client, refresh)
    quarters = fetch.quarter_ends(latest, config.QUARTERS)
    certs = [row["CERT"] for row in institutions.rows]
    financials = fetch.fetch_financials(client, certs, quarters, refresh, version)

    with psycopg.connect(config.OWNER_DSN) as conn:
        store.replace_all(conn, institutions, financials)
        stored = {t: store.count_rows(conn, t) for t in ("institutions", "financials")}

    print(f"Quarters: {quarters[-1]} to {quarters[0]} ({len(quarters)} quarter ends)")
    print(f"API requests: {client.network_calls} sent, {client.cache_hits} answered from cache")
    ok = True
    for name, fetched in (("institutions", institutions), ("financials", financials)):
        match = stored[name] == fetched.api_total
        ok = ok and match
        print(
            f"{name}: API says {fetched.api_total}, database has {stored[name]} "
            f"-> {'match' if match else 'MISMATCH'}  (data version {fetched.index_name})"
        )
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load FDIC institutions and financials.")
    parser.add_argument("--refresh", action="store_true", help="ignore the cache and ask the API again")
    sys.exit(0 if run(parser.parse_args().refresh) else 1)
