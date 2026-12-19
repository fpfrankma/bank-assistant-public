"""What the tool server is started with. No database, no model."""

from __future__ import annotations

from bankassist.session import server_environment


def test_the_projects_own_settings_reach_the_tool_server_and_nothing_else_does(monkeypatch) -> None:
    monkeypatch.setenv("BANK_READER_DSN", "postgresql://bank_reader:x@localhost:5433/another")
    monkeypatch.setenv("BANK_RELEVANCE_THRESHOLD", "4.0")
    monkeypatch.setenv("SOME_OTHER_SECRET", "not for the tools")
    env = server_environment()
    assert env["BANK_READER_DSN"].endswith("/another") and env["BANK_RELEVANCE_THRESHOLD"] == "4.0"
    assert "SOME_OTHER_SECRET" not in env
    assert "PATH" in env or "Path" in env
