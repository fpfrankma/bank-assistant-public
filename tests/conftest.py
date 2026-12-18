"""Shared test helpers."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from bankassist import config


def pytest_configure(config: pytest.Config) -> None:
    # pyproject sets --basetemp=data/pytest-tmp. pytest creates only the last folder, and data/ is
    # not in a fresh checkout (it is ignored by git), so create the folder above it here.
    if config.option.basetemp:
        Path(config.option.basetemp).parent.mkdir(parents=True, exist_ok=True)


def _refuse_write(conn: psycopg.Connection, statement: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with conn.transaction(force_rollback=True):
            conn.execute(statement)


@pytest.fixture
def refused_write():
    """Assert that a write is refused for lack of privilege, and change nothing even if it is not.

    Two guards, because these tests run against the real database: each statement is written to touch
    no row ("WHERE false"; PostgreSQL checks the privilege before it looks at any row), and it runs in
    a transaction that is always rolled back. If a permission ever regresses, the test fails and the
    data is still intact.
    """
    return _refuse_write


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
