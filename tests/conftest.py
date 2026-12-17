"""Shared test helpers."""

from __future__ import annotations

import psycopg
import pytest

from bankassist import config


@pytest.fixture(scope="session")
def reader() -> psycopg.Connection:
    """A read-only connection to the loaded database, or a skip if there is none."""
    try:
        conn = psycopg.connect(config.READER_DSN, connect_timeout=3, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("no PostgreSQL server at BANK_READER_DSN")
    if conn.execute("SELECT count(*) FROM financials").fetchone()[0] == 0:
        pytest.skip("the database is empty; run python -m bankassist.load")
    yield conn
    conn.close()
