"""A document file is kept, but only as long as documents.yaml lists that edition."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from bankassist import config, doc_fetch


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=str(request.url).encode())

    real = httpx.Client
    monkeypatch.setattr(doc_fetch.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    monkeypatch.setattr(config, "MIN_SECONDS_BETWEEN_REQUESTS", 0)
    return asked


def entry(url: str, published: str = "2025-01-01") -> dict:
    return {"id": "a", "format": "pdf", "url": url, "published": published}


def test_a_changed_entry_is_fetched_again(tmp_path: Path, web: list[str]) -> None:
    old, new = entry("https://example.org/1"), entry("https://example.org/2", "2026-01-01")
    assert [doc_fetch.fetch_all([doc], tmp_path) for doc in (old, old, new, new)] == [1, 0, 1, 0]
    assert (tmp_path / "a.pdf").read_bytes() == b"https://example.org/2"
    assert doc_fetch.fetch_all([{**new, "published": "2026-06-01"}], tmp_path) == 1  # same address, later edition


def test_a_file_from_before_the_record_is_kept(tmp_path: Path, web: list[str]) -> None:
    (tmp_path / "a.pdf").write_bytes(b"kept")
    assert doc_fetch.fetch_all([entry("https://example.org/1")], tmp_path) == 0
    assert (tmp_path / "a.pdf").read_bytes() == b"kept"
    assert doc_fetch.fetch_all([entry("https://example.org/2")], tmp_path) == 1
