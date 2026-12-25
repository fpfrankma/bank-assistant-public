"""What the tool server is started with. No database, no model."""

from __future__ import annotations

import asyncio

import pytest

from bankassist.session import server_environment, tool_result, tool_session


def test_the_projects_own_settings_reach_the_tool_server_and_nothing_else_does(monkeypatch) -> None:
    monkeypatch.setenv("BANK_READER_DSN", "postgresql://bank_reader:x@localhost:5433/another")
    monkeypatch.setenv("BANK_RELEVANCE_THRESHOLD", "4.0")
    monkeypatch.setenv("SOME_OTHER_SECRET", "not for the tools")
    env = server_environment()
    assert env["BANK_READER_DSN"].endswith("/another") and env["BANK_RELEVANCE_THRESHOLD"] == "4.0"
    assert "SOME_OTHER_SECRET" not in env
    assert "PATH" in env or "Path" in env


def test_a_moved_model_cache_reaches_the_tool_server(monkeypatch) -> None:
    monkeypatch.setenv("HF_HOME", "D:/hf")
    monkeypatch.setenv("HF_TOKEN", "not for the tools")
    env = server_environment()
    assert env["HF_HOME"] == "D:/hf" and "HF_TOKEN" not in env


def test_a_refusal_is_a_result_and_a_broken_tool_is_not() -> None:
    assert tool_result('{"ok": false, "error": "invalid_input"}') == {"ok": False, "error": "invalid_input"}
    for text in ("", "Error executing tool get_metric: connection lost", "[]", '{"detail": "x"}'):
        with pytest.raises(RuntimeError):
            tool_result(text)


@pytest.mark.db
def test_the_real_servers_refusals_arrive_as_results(reader) -> None:
    async def ask():
        async with tool_session("wisconsin_desk") as (_, call_tool):
            return [await call_tool("get_metric", {"metric": "return_on_assets", "certs": certs, "end_quarter": end})
                    for certs, end in (([20296], "2019-03-31"), ([27210], "2026-09-30"), ([20296], "2026-09-30"))]
    old, other, good = asyncio.run(ask())
    assert (old["error"], other["error"], good["ok"]) == ("invalid_input", "permission_denied", True)
