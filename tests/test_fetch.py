"""Scope, quarter arithmetic and paging, tested with a stand-in client."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from bankassist import fetch


class StubClient:
    """Answers `get` from a function and records the params it was given."""

    def __init__(self, answer) -> None:
        self.answer = answer
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, endpoint: str, params: dict[str, str], refresh: bool = False) -> dict[str, Any]:
        self.calls.append((endpoint, params))
        return self.answer(endpoint, params)

    def forget(self, endpoint: str, params: dict[str, str]) -> None:
        self.calls.append(("forget", params))


def payload(rows: list[dict[str, Any]], total: int, version: str = "index_v1") -> dict[str, Any]:
    return {
        "meta": {"total": total, "index": {"name": version}},
        "data": [{"data": row} for row in rows],
    }


def test_quarter_ends_cross_year_boundaries() -> None:
    assert fetch.quarter_ends(date(2026, 9, 30), 5) == [
        date(2026, 9, 30),
        date(2026, 6, 30),
        date(2026, 3, 31),
        date(2025, 12, 31),
        date(2025, 9, 30),
    ]


def test_twelve_quarters_span_three_years() -> None:
    ends = fetch.quarter_ends(date(2026, 9, 30), 12)
    assert len(ends) == 12
    assert ends[-1] == date(2023, 12, 31)


def test_scope_filter_is_under_ten_billion_in_thousands() -> None:
    assert fetch.scope_filter() == "STALP:(WI OR OK) AND ACTIVE:1 AND ASSET:[* TO 9999999]"


def test_date_parsers_handle_both_api_formats() -> None:
    assert fetch.parse_yyyymmdd("20260930") == date(2026, 9, 30)  # financials
    assert fetch.parse_mmddyyyy("09/30/2026") == date(2026, 9, 30)  # institutions


def test_paging_continues_until_the_api_total_is_reached(monkeypatch) -> None:
    monkeypatch.setattr(fetch, "PAGE_SIZE", 2)
    everything = [{"CERT": n} for n in range(5)]

    def answer(endpoint, params):
        offset = int(params["offset"])
        return payload(everything[offset : offset + 2], total=5)

    client = StubClient(answer)
    result = fetch.fetch_institutions(client)
    assert result.rows == everything
    assert result.api_total == 5
    assert [call[1]["offset"] for call in client.calls] == ["0", "2", "4"]


def test_fewer_rows_than_the_api_total_is_an_error() -> None:
    client = StubClient(lambda endpoint, params: payload([], total=3))
    with pytest.raises(RuntimeError, match="reported 3 rows but returned 0"):
        fetch.fetch_institutions(client)


def test_financials_are_requested_in_groups_of_banks(monkeypatch) -> None:
    monkeypatch.setattr(fetch, "CERTS_PER_REQUEST", 2)

    def answer(endpoint, params):
        group = params["filters"].split("CERT:(")[1].split(")")[0].split(" OR ")
        return payload([{"CERT": int(c), "REPDTE": "20260930"} for c in group], total=len(group))

    client = StubClient(answer)
    result = fetch.fetch_financials(client, [10, 20, 30], [date(2026, 9, 30), date(2026, 6, 30)])
    assert [call[1]["filters"] for call in client.calls] == [
        "CERT:(10 OR 20) AND REPDTE:(20260930 OR 20260630)",
        "CERT:(30) AND REPDTE:(20260930 OR 20260630)",
    ]
    assert result.api_total == 3
    assert [row["CERT"] for row in result.rows] == [10, 20, 30]


def test_a_new_data_version_between_pages_stops_the_load(monkeypatch) -> None:
    """Without this, rows from two FDIC versions would be stored under the last one's name."""
    monkeypatch.setattr(fetch, "PAGE_SIZE", 2)
    everything = [{"CERT": n} for n in range(4)]
    client = StubClient(lambda endpoint, params: payload(everything[int(params["offset"]):int(params["offset"]) + 2], total=4,
                                                         version="index_v1" if params["offset"] == "0" else "index_v2"))
    with pytest.raises(RuntimeError, match="changed during the load"):
        fetch.fetch_institutions(client)


def test_a_new_data_version_between_groups_of_banks_stops_the_load(monkeypatch) -> None:
    monkeypatch.setattr(fetch, "CERTS_PER_REQUEST", 1)

    def answer(endpoint, params):
        cert = int(params["filters"].split("CERT:(")[1].split(")")[0])
        return payload([{"CERT": cert, "REPDTE": "20260930"}], total=1, version=f"index_v{cert}")

    with pytest.raises(RuntimeError, match=r"index_v1, then index_v2"):
        fetch.fetch_financials(StubClient(answer), [1, 2], [date(2026, 9, 30)])


def test_a_new_data_version_after_the_latest_quarter_was_read_stops_the_load() -> None:
    """The fourth review: the quarters were chosen from one version and the rows came from the next, and both
    groups agreed with each other, so nothing noticed. The probe's version is now the first one seen."""
    def answer(endpoint, params):
        if params["fields"] == "REPDTE":
            return payload([{"REPDTE": "20260630"}], total=1, version="index_v1")
        return payload([{"CERT": 1, "REPDTE": "20260630"}], total=1, version="index_v2")

    client = StubClient(answer)
    latest, version = fetch.fetch_latest_report_date(client)
    assert (latest, version) == (date(2026, 6, 30), "index_v1")
    with pytest.raises(RuntimeError, match=r"index_v1, then index_v2"):
        fetch.fetch_financials(client, [1], [latest], version=version)
