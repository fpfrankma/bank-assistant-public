"""The client's three promises: cache, throttle, retry. No network is used."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from bankassist.fdic_client import FdicClient, FdicError


class FakeTime:
    """A clock that only moves when the client sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def clock(self) -> float:
        return self.now


def make_client(tmp_path: Path, responses: list[httpx.Response | Exception]):
    """A client whose HTTP layer hands out `responses` in order."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        item = responses[len(calls) - 1]
        if isinstance(item, Exception):
            raise item
        return item

    fake = FakeTime()
    client = FdicClient(
        "https://example.test/banks",
        tmp_path,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=fake.sleep,
        clock=fake.clock,
    )
    return client, calls, fake


def ok(body: str = '{"meta": {"total": 0}, "data": []}') -> httpx.Response:
    return httpx.Response(200, text=body)


def test_second_identical_request_is_answered_from_disk(tmp_path: Path) -> None:
    client, calls, _ = make_client(tmp_path, [ok()])
    first = client.get("institutions", {"filters": "STALP:WI"})
    second = client.get("institutions", {"filters": "STALP:WI"})
    assert first == second
    assert len(calls) == 1
    assert (client.network_calls, client.cache_hits) == (1, 1)


def test_different_params_are_cached_separately(tmp_path: Path) -> None:
    client, calls, _ = make_client(tmp_path, [ok(), ok()])
    client.get("institutions", {"filters": "STALP:WI"})
    client.get("institutions", {"filters": "STALP:OK"})
    assert len(calls) == 2


def test_refresh_ignores_the_cache(tmp_path: Path) -> None:
    client, calls, _ = make_client(tmp_path, [ok(), ok()])
    client.get("institutions", {"filters": "STALP:WI"})
    client.get("institutions", {"filters": "STALP:WI"}, refresh=True)
    assert len(calls) == 2


def test_requests_are_at_least_one_second_apart(tmp_path: Path) -> None:
    client, _, fake = make_client(tmp_path, [ok(), ok(), ok()])
    for state in ("WI", "OK", "IA"):
        client.get("institutions", {"filters": f"STALP:{state}"})
    assert fake.sleeps == [1.0, 1.0]  # no wait before the first request


def test_server_errors_are_retried_with_growing_delays(tmp_path: Path) -> None:
    responses = [httpx.Response(503), httpx.ConnectError("down"), httpx.Response(429), ok()]
    client, calls, fake = make_client(tmp_path, responses)
    client.get("financials", {"filters": "CERT:1"})
    assert len(calls) == 4
    # Each retry sleeps the backoff (2, 4, 8) and then the 1-second spacing is
    # already satisfied, so no extra throttle sleep appears.
    assert fake.sleeps == [2.0, 4.0, 8.0]


def test_gives_up_after_max_tries_and_caches_nothing(tmp_path: Path) -> None:
    client, calls, _ = make_client(tmp_path, [httpx.Response(500)] * 5)
    with pytest.raises(FdicError, match="gave up"):
        client.get("financials", {"filters": "CERT:1"})
    assert len(calls) == 5
    assert not list(tmp_path.rglob("*.json"))


def test_client_errors_are_not_retried(tmp_path: Path) -> None:
    client, calls, _ = make_client(tmp_path, [httpx.Response(400, text="bad filter")])
    with pytest.raises(FdicError, match="HTTP 400"):
        client.get("financials", {"filters": "nonsense"})
    assert len(calls) == 1


def test_a_body_that_is_not_json_is_not_cached(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path, [ok("<html>maintenance</html>")])
    with pytest.raises(ValueError):
        client.get("institutions", {"filters": "STALP:WI"})
    assert not list(tmp_path.rglob("*.json"))


def test_an_incomplete_reply_is_asked_for_again(tmp_path: Path) -> None:
    from bankassist import fetch
    short = '{"meta": {"total": 3, "index": {"name": "v1"}}, "data": []}'
    whole = '{"meta": {"total": 1, "index": {"name": "v1"}}, "data": [{"data": {"CERT": 1}}]}'
    client = make_client(tmp_path, [ok(short), ok(whole)])[0]
    with pytest.raises(RuntimeError, match="reported 3 rows but returned 0"):
        fetch.fetch_institutions(client)
    assert fetch.fetch_institutions(client).rows == [{"CERT": 1}]
