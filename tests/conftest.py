"""Shared test helpers."""

from __future__ import annotations

import socket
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


def _something_listens(dsn: str) -> bool:
    where = psycopg.conninfo.conninfo_to_dict(dsn)
    try:
        socket.create_connection((where.get("host") or "localhost", int(where.get("port") or 5432)), timeout=3).close()
    except OSError:
        return False
    return True


@pytest.fixture(scope="session")
def reader() -> psycopg.Connection:
    """A read-only connection to the loaded database, or a skip if there is none."""
    try:
        conn = psycopg.connect(config.READER_DSN, connect_timeout=3, autocommit=True)
    except psycopg.OperationalError:
        if _something_listens(config.READER_DSN):
            raise  # a server that turns the reader away (wrong password, no such role) is a fault, not a missing server
        pytest.skip("no PostgreSQL server at BANK_READER_DSN")
    if conn.execute("SELECT count(*) FROM financials").fetchone()[0] == 0:
        pytest.skip("the database is empty; run python -m bankassist.load")
    yield conn
    conn.close()
