"""Loading into a real PostgreSQL, in a disposable database that these tests create and then drop.

The database gets a new random name on every run (bank_test_<12 hex digits>), so no existing database is
ever dropped or reused: if the name were somehow taken, CREATE DATABASE fails and nothing is touched.
Only the database this module created is dropped afterwards. Skipped when no server is reachable.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import psycopg
import pytest
from psycopg import conninfo, sql

from bankassist import config, initdb, store
from bankassist.fetch import Fetched

pytestmark = pytest.mark.db


def disposable_name() -> str:
    return f"bank_test_{uuid.uuid4().hex[:12]}"


@pytest.fixture(scope="module")
def dsns() -> tuple[str, str]:
    """(owner DSN, reader DSN) for a database created here, and dropped here only because it was created here."""
    try:
        admin = psycopg.connect(config.OWNER_DSN, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("no PostgreSQL server at BANK_OWNER_DSN")
    name = disposable_name()
    with admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))  # fails, touching nothing, if taken
        try:
            owner = conninfo.make_conninfo(config.OWNER_DSN, dbname=name)
            reader = conninfo.make_conninfo(config.READER_DSN, dbname=name)
            # Roles are shared by the whole server: init_db creates only missing ones and changes no password.
            initdb.init_db(owner, config.READER_PASSWORD, config.TENANT_PASSWORD)
            yield owner, reader
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def test_the_disposable_database_name_is_new_each_time() -> None:
    names = {disposable_name() for _ in range(100)}
    assert len(names) == 100 and all(n.startswith("bank_test_") and n != "bank_test" for n in names)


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


def test_the_reader_role_can_read_and_cannot_write(dsns, refused_write) -> None:
    with psycopg.connect(dsns[0]) as conn:
        store.replace_all(conn, institutions([1]), financials([1]))
    with psycopg.connect(dsns[1], autocommit=True) as reader:
        assert reader.execute("SELECT count(*) FROM institutions").fetchone()[0] == 1
        for statement in (
            "INSERT INTO institutions (cert, name, stalp, active) SELECT 5, 'x', 'WI', 1 WHERE false",
            "UPDATE financials SET asset = 0 WHERE false",
            "DELETE FROM financials WHERE false",
            "CREATE TABLE scratch (n integer)",  # rolled back if it were ever allowed
        ):
            refused_write(reader, statement)
        assert reader.execute("SELECT count(*) FROM financials").fetchone()[0] == 2
