"""Create the tables and the read-only role. Safe to run more than once.

Run with:  python -m bankassist.initdb
           python -m bankassist.initdb --reset   (drop the tables first)

The tables hold only data that the loader can put back from its cache, so a
change to the columns is made by resetting and loading again.
"""

from __future__ import annotations

import sys

import psycopg
from psycopg import sql

from bankassist import config

SCHEMA_FILE = config.PROJECT_ROOT / "db" / "schema.sql"
READER_ROLE = "bank_reader"


def init_db(owner_dsn: str, reader_password: str, reset: bool = False) -> None:
    with psycopg.connect(owner_dsn) as conn:
        if reset:
            conn.execute("DROP TABLE IF EXISTS financials, institutions, load_state, chunks, documents, index_state")
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        exists = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (READER_ROLE,)
        ).fetchone()
        if not exists:
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(READER_ROLE), sql.Literal(reader_password)
                )
            )
        # The reader may look at the tables and do nothing else. Stage 3's
        # tools connect as this role, so a tool cannot write even if asked to.
        conn.execute(
            sql.SQL(
                "GRANT SELECT ON institutions, financials, load_state, documents, chunks, index_state TO {}"
            ).format(
                sql.Identifier(READER_ROLE)
            )
        )


if __name__ == "__main__":
    init_db(config.OWNER_DSN, config.READER_PASSWORD, reset="--reset" in sys.argv)
    print("Database schema and read-only role are in place.")
