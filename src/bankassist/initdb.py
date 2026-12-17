"""Create the tables and the read-only role. Safe to run more than once.

Run with:  python -m bankassist.initdb
"""

from __future__ import annotations

import psycopg
from psycopg import sql

from bankassist import config

SCHEMA_FILE = config.PROJECT_ROOT / "db" / "schema.sql"
READER_ROLE = "bank_reader"


def init_db(owner_dsn: str, reader_password: str) -> None:
    with psycopg.connect(owner_dsn) as conn:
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
            sql.SQL("GRANT SELECT ON institutions, financials, load_state TO {}").format(
                sql.Identifier(READER_ROLE)
            )
        )


if __name__ == "__main__":
    init_db(config.OWNER_DSN, config.READER_PASSWORD)
    print("Database schema and read-only role are in place.")
