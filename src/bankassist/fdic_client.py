"""A polite HTTP client for the FDIC BankFind API.

It does three things and nothing else: waits between requests, retries
failures with growing delays, and saves every raw response to disk so a
repeated request is answered from the saved file instead of the API.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import httpx

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class FdicError(RuntimeError):
    """The API could not be read after all retries, or returned a client error."""


class FdicClient:
    def __init__(
        self,
        base_url: str,
        cache_dir: Path,
        min_interval_s: float = 1.0,
        max_tries: int = 5,
        backoff_s: float = 2.0,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.cache_dir = cache_dir
        self.min_interval_s = min_interval_s
        self.max_tries = max_tries
        self.backoff_s = backoff_s
        self.http = http or httpx.Client(timeout=60.0)
        self.sleep = sleep
        self.clock = clock
        self.network_calls = 0
        self.cache_hits = 0
        self._last_call: float | None = None

    def get(self, endpoint: str, params: dict[str, str], refresh: bool = False) -> dict[str, Any]:
        """Return the parsed JSON for one request, from the cache when possible."""
        path = self._cache_path(endpoint, params)
        if path.exists() and not refresh:
            self.cache_hits += 1
            body = json.loads(path.read_text(encoding="utf-8"))["body"]
            return _parse(body)

        body = self._fetch(endpoint, params)
        parsed = _parse(body)  # fail here, before caching, if the body is not JSON
        record = {
            "endpoint": endpoint,
            "params": params,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "body": body,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record), encoding="utf-8")
        tmp.replace(path)  # a crash mid-write never leaves a half-written cache file
        return parsed

    def forget(self, endpoint: str, params: dict[str, str]) -> None:
        """Drop one saved reply: it was valid JSON, but the caller found it incomplete. The next run asks again."""
        self._cache_path(endpoint, params).unlink(missing_ok=True)

    def _cache_path(self, endpoint: str, params: dict[str, str]) -> Path:
        key = json.dumps([endpoint, sorted(params.items())])
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        return self.cache_dir / endpoint / f"{digest}.json"

    def _fetch(self, endpoint: str, params: dict[str, str]) -> str:
        url = f"{self.base_url}/{endpoint}"
        for attempt in range(1, self.max_tries + 1):
            self._wait_for_turn()
            self.network_calls += 1
            try:
                response = self.http.get(url, params=params)
            except httpx.TransportError as exc:
                problem = repr(exc)
            else:
                if response.status_code == 200:
                    return response.text
                problem = f"HTTP {response.status_code}"
                if response.status_code not in RETRYABLE_STATUS:
                    raise FdicError(f"{problem} from {url}: {response.text[:200]}")
            if attempt < self.max_tries:
                self.sleep(self.backoff_s * 2 ** (attempt - 1))  # 2, 4, 8, 16 seconds
        raise FdicError(f"gave up on {url} after {self.max_tries} tries: {problem}")

    def _wait_for_turn(self) -> None:
        if self._last_call is not None:
            remaining = self.min_interval_s - (self.clock() - self._last_call)
            if remaining > 0:
                self.sleep(remaining)
        self._last_call = self.clock()


def _parse(body: str) -> dict[str, Any]:
    # Decimal keeps published ratios exactly as the API printed them.
    return json.loads(body, parse_float=Decimal)
