"""Write fetched rows into PostgreSQL, and count what is there.

The load replaces the whole contents in one transaction. Afterwards the
database holds exactly the fetched rows: no leftovers from an earlier load,
and other connections never see a half-loaded state.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import psycopg
from psycopg import sql

from bankassist import fields
from bankassist.fetch import Fetched, parse_mmddyyyy, parse_yyyymmdd


def replace_all(conn: psycopg.Connection, institutions: Fetched, financials: Fetched) -> None:
    inst_rows = [{**r, "REPDTE": parse_mmddyyyy(r["REPDTE"])} for r in institutions.rows]
    fin_rows = [{**r, "REPDTE": parse_yyyymmdd(r["REPDTE"])} for r in financials.rows]
    now = datetime.now(timezone.utc)
    with conn.transaction():
        conn.execute("DELETE FROM financials")
        conn.execute("DELETE FROM institutions")
        _insert(conn, "institutions", list(fields.INSTITUTION_FIELDS), inst_rows)
        _insert(conn, "financials", list(fields.FINANCIAL_FIELDS), fin_rows)
        for endpoint, fetched in (("institutions", institutions), ("financials", financials)):
            conn.execute(
                """
                INSERT INTO load_state (endpoint, index_name, api_total, rows_stored, loaded_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (endpoint) DO UPDATE SET
                    index_name = EXCLUDED.index_name, api_total = EXCLUDED.api_total,
                    rows_stored = EXCLUDED.rows_stored, loaded_at = EXCLUDED.loaded_at
                """,
                (endpoint, fetched.index_name, fetched.api_total, len(fetched.rows), now),
            )


def count_rows(conn: psycopg.Connection, table: str) -> int:
    query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
    return conn.execute(query).fetchone()[0]


def _insert(
    conn: psycopg.Connection, table: str, columns: list[str], rows: list[dict[str, Any]]
) -> None:
    # Column names come from fields.py, never from the API response or a user.
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(c.lower()) for c in columns),
        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
    )
    with conn.cursor() as cur:
        cur.executemany(query, [[row.get(c) for c in columns] for row in rows])
