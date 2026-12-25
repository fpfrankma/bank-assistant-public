"""Decide which API requests to make, and collect their rows.

This file knows the scope (which banks, which quarters). It does not know
about HTTP details (fdic_client.py) or the database (store.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from bankassist import config, fields
from bankassist.fdic_client import FdicClient

PAGE_SIZE = 10_000  # the API's documented maximum for `limit`
CERTS_PER_REQUEST = 50  # keeps the filter, and so the URL, short


@dataclass
class Fetched:
    """Rows from one endpoint, plus what the API said about them."""

    rows: list[dict[str, Any]]
    api_total: int  # the API's own count of matching rows (meta.total)
    index_name: str  # the API's data version, e.g. risview_20261119164126


def scope_filter() -> str:
    states = " OR ".join(config.STATES)
    ceiling = config.ASSET_CEILING_THOUSANDS - 1  # ranges are inclusive; scope is "under"
    return f"STALP:({states}) AND ACTIVE:1 AND ASSET:[* TO {ceiling}]"


def quarter_ends(latest: date, count: int) -> list[date]:
    """The `count` quarter-end dates up to and including `latest`, newest first."""
    ends = [latest]
    while len(ends) < count:
        first_of_quarter = ends[-1].replace(day=1, month=ends[-1].month - 2)
        ends.append(first_of_quarter - timedelta(days=1))
    return ends


def fetch_institutions(client: FdicClient, refresh: bool = False) -> Fetched:
    params = {
        "filters": scope_filter(),
        "fields": ",".join(fields.INSTITUTION_FIELDS),
        "sort_by": "CERT",
        "sort_order": "ASC",
    }
    return _fetch_all_pages(client, "institutions", params, refresh)


def fetch_latest_report_date(client: FdicClient, refresh: bool = False) -> tuple[date, str]:
    """The latest quarter end with data, and the data version it was read from."""
    states = " OR ".join(config.STATES)
    params = {
        "filters": f"STALP:({states})",
        "fields": "REPDTE",
        "sort_by": "REPDTE",
        "sort_order": "DESC",
        "limit": "1",
        "format": "json",
    }
    payload = client.get("financials", params, refresh)
    return parse_yyyymmdd(payload["data"][0]["data"]["REPDTE"]), payload["meta"]["index"]["name"]


def fetch_financials(
    client: FdicClient, certs: list[int], quarters: list[date], refresh: bool = False, version: str = ""
) -> Fetched:
    """One row per bank per quarter, asked for in groups of banks. `version` is the data version the quarters
    were chosen from: every group must come from it too."""
    dates = " OR ".join(q.strftime("%Y%m%d") for q in quarters)
    rows: list[dict[str, Any]] = []
    api_total = 0
    index_name = version
    for start in range(0, len(certs), CERTS_PER_REQUEST):
        group = " OR ".join(str(c) for c in certs[start : start + CERTS_PER_REQUEST])
        params = {
            "filters": f"CERT:({group}) AND REPDTE:({dates})",
            "fields": ",".join(fields.FINANCIAL_FIELDS),
            "sort_by": "REPDTE",
            "sort_order": "DESC",
        }
        part = _fetch_all_pages(client, "financials", params, refresh)
        rows.extend(part.rows)
        api_total += part.api_total
        index_name = _same_version(index_name, part.index_name, "financials")
    return Fetched(rows, api_total, index_name)


def _same_version(seen: str, new: str, endpoint: str) -> str:
    """A load is stored under one data version. If the FDIC published a new one partway through, stop."""
    if seen and new != seen:
        raise RuntimeError(f"{endpoint}: the FDIC data version changed during the load ({seen}, then {new}); "
                           "nothing was stored. Run the load again with --refresh.")
    return new


def parse_yyyymmdd(text: str) -> date:
    return date(int(text[0:4]), int(text[4:6]), int(text[6:8]))


def parse_mmddyyyy(text: str) -> date:
    month, day, year = text.split("/")
    return date(int(year), int(month), int(day))


def _fetch_all_pages(
    client: FdicClient, endpoint: str, params: dict[str, str], refresh: bool
) -> Fetched:
    rows: list[dict[str, Any]] = []
    index_name = ""
    asked = []
    while True:
        page = {**params, "limit": str(PAGE_SIZE), "offset": str(len(rows)), "format": "json"}
        asked.append(page)
        payload = client.get(endpoint, page, refresh)
        index_name = _same_version(index_name, payload["meta"]["index"]["name"], endpoint)
        rows.extend(item["data"] for item in payload["data"])
        total = int(payload["meta"]["total"])
        if len(rows) >= total or not payload["data"]:
            break
    if len(rows) != total:
        for page in asked:
            client.forget(endpoint, page)
        raise RuntimeError(f"{endpoint}: API reported {total} rows but returned {len(rows)}; nothing was stored. Run the load again.")
    return Fetched(rows, total, index_name)
