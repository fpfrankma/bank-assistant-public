"""Loading into a real PostgreSQL, in a scratch database called bank_test.

These tests are skipped when no database server is reachable.
"""

from __future__ import annotations

from decimal import Decimal

import psycopg
import pytest
from psycopg import conninfo

from bankassist import config, initdb, store
from bankassist.fetch import Fetched

pytestmark = pytest.mark.db
TEST_DB = "bank_test"


@pytest.fixture(scope="module")
def dsns() -> tuple[str, str]:
    """(owner DSN, reader DSN) for a freshly created scratch database."""
    try:
        admin = psycopg.connect(config.OWNER_DSN, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("no PostgreSQL server at BANK_OWNER_DSN")
    admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    admin.execute(f"CREATE DATABASE {TEST_DB}")
    owner = conninfo.make_conninfo(config.OWNER_DSN, dbname=TEST_DB)
    reader = conninfo.make_conninfo(config.READER_DSN, dbname=TEST_DB)
    initdb.init_db(owner, config.READER_PASSWORD, config.TENANT_PASSWORD)
    yield owner, reader
    admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    admin.close()


def institutions(certs: list[int]) -> Fetched:
    rows = [
        {"CERT": c, "NAME": f"Bank {c}", "CITY": "Madison", "STALP": "WI", "ACTIVE": 1,
         "ASSET": 1000 * c, "REPDTE": "09/30/2026"}
        for c in certs
    ]
    return Fetched(rows, len(rows), "institutions_v1")


def financials(certs: list[int], dates: tuple[str, ...] = ("20260930", "20260630")) -> Fetched:
    rows = [
        {"CERT": c, "REPDTE": d, "ASSET": 1000 * c, "DEP": 800 * c, "ROA": Decimal("1.2345678901234567")}
        for c in certs
        for d in dates
    ]
    return Fetched(rows, len(rows), "risview_v1")


def counts(conn: psycopg.Connection) -> tuple[int, int]:
    return store.count_rows(conn, "institutions"), store.count_rows(conn, "financials")


def test_loading_twice_gives_the_same_contents(dsns) -> None:
    with psycopg.connect(dsns[0]) as conn:
        store.replace_all(conn, institutions([1, 2, 3]), financials([1, 2, 3]))
        first = conn.execute("SELECT * FROM financials ORDER BY cert, repdte").fetchall()
        store.replace_all(conn, institutions([1, 2, 3]), financials([1, 2, 3]))
        second = conn.execute("SELECT * FROM financials ORDER BY cert, repdte").fetchall()
        assert counts(conn) == (3, 6)
        assert first == second
        assert store.count_rows(conn, "load_state") == 2


def test_a_bank_that_left_the_scope_leaves_no_rows_behind(dsns) -> None:
    with psycopg.connect(dsns[0]) as conn:
        store.replace_all(conn, institutions([1, 2, 3]), financials([1, 2, 3]))
        store.replace_all(conn, institutions([1, 2]), financials([1, 2]))
        assert counts(conn) == (2, 4)


def test_a_failed_load_keeps_the_previous_contents(dsns) -> None:
    with psycopg.connect(dsns[0]) as conn:
        store.replace_all(conn, institutions([1, 2]), financials([1, 2]))
        conn.commit()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            # Bank 99 has figures but is not in the institutions list.
            store.replace_all(conn, institutions([1]), financials([1, 99]))
        assert counts(conn) == (2, 4)


def test_values_are_stored_exactly_and_missing_fields_are_null(dsns) -> None:
    with psycopg.connect(dsns[0]) as conn:
        store.replace_all(conn, institutions([7]), financials([7], ("20260930",)))
        row = conn.execute("SELECT repdte::text, asset, roa, nimy FROM financials").fetchone()
        assert row == ("2026-09-30", Decimal("7000"), Decimal("1.2345678901234567"), None)


def test_the_reader_role_can_read_and_cannot_write(dsns) -> None:
    with psycopg.connect(dsns[0]) as conn:
        store.replace_all(conn, institutions([1]), financials([1]))
    with psycopg.connect(dsns[1], autocommit=True) as reader:
        assert reader.execute("SELECT count(*) FROM institutions").fetchone()[0] == 1
        for statement in (
            "INSERT INTO institutions (cert, name, stalp, active) VALUES (5, 'x', 'WI', 1)",
            "UPDATE financials SET asset = 0",
            "DELETE FROM financials",
            "CREATE TABLE scratch (n integer)",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                reader.execute(statement)
