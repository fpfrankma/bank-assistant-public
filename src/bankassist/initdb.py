"""Create the tables, the read-only roles and the row-level security. Safe to run more than once.

Run with:  python -m bankassist.initdb
           python -m bankassist.initdb --reset   (drop the tables first)

The tables hold only data that the loader can put back from its cache, so a
change to the columns is made by resetting and loading again.

Two kinds of read-only role:
    bank_reader             sees every row. The evaluator and the reports use it.
    bank_tenant_<tenant>    one per tenant in tenants.yaml. The tool server connects as
                            its tenant's role, and the database returns only that
                            tenant's banks, their figures, and documents in its collections.
Run again after tenants.yaml changes.
"""

from __future__ import annotations

import sys

import psycopg
import yaml
from psycopg import sql

from bankassist import config
from bankassist.permissions import TENANTS_FILE

SCHEMA_FILE = config.PROJECT_ROOT / "db" / "schema.sql"
READER_ROLE = "bank_reader"


def init_db(owner_dsn: str, reader_password: str, tenant_password: str, reset: bool = False) -> None:
    with psycopg.connect(owner_dsn) as conn:
        if reset:
            conn.execute("DROP TABLE IF EXISTS financials, institutions, load_state, chunks, documents, index_state,"
                         " tenant_banks, tenant_collections")
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        tenants = yaml.safe_load(TENANTS_FILE.read_text(encoding="utf-8"))["tenants"]
        roles = {READER_ROLE: reader_password} | {config.tenant_role(name): tenant_password for name in tenants}
        for role, password in roles.items():
            if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
                conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role)))
            # Also for a role that exists: a changed password has to replace the old one, not leave it working.
            conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
            # Each role may look at the tables and do nothing else, so a tool cannot write even if asked to.
            conn.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(
                sql.SQL(", ").join(map(sql.Identifier, TABLES)), sql.Identifier(role)))

        conn.execute("DELETE FROM tenant_banks")
        conn.execute("DELETE FROM tenant_collections")
        for name, tenant in tenants.items():
            role = config.tenant_role(name)
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO tenant_banks VALUES (%s, %s)", [(role, cert) for cert in tenant["banks"]])
                cur.executemany("INSERT INTO tenant_collections VALUES (%s, %s)",
                                [(role, c) for c in tenant["document_collections"]])

        tenant_roles = sql.SQL(", ").join(sql.Identifier(config.tenant_role(name)) for name in tenants)
        for table, rule in OWN_ROWS.items():
            conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(sql.Identifier(table)))
            for policy in ("every_row_for_reader", "own_rows_for_tenant"):
                conn.execute(sql.SQL("DROP POLICY IF EXISTS {} ON {}").format(sql.Identifier(policy), sql.Identifier(table)))
            conn.execute(sql.SQL("CREATE POLICY every_row_for_reader ON {} FOR SELECT TO {} USING (true)").format(
                sql.Identifier(table), sql.Identifier(READER_ROLE)))
            conn.execute(sql.SQL("CREATE POLICY own_rows_for_tenant ON {} FOR SELECT TO {} USING ({})").format(
                sql.Identifier(table), tenant_roles, sql.SQL(rule)))


TABLES = ("institutions", "financials", "load_state", "documents", "chunks", "index_state", "tenant_banks", "tenant_collections")
# The rows a tenant's role may see, table by table. A table not listed here has no tenant data in it.
OWN_ROWS = {
    "institutions": "cert IN (SELECT cert FROM tenant_banks WHERE db_role = current_user)",
    "financials": "cert IN (SELECT cert FROM tenant_banks WHERE db_role = current_user)",
    "documents": "collection IN (SELECT collection FROM tenant_collections WHERE db_role = current_user)",
    "chunks": ("doc_id IN (SELECT d.doc_id FROM documents d JOIN tenant_collections t ON t.collection = d.collection"
               " WHERE t.db_role = current_user)"),
    "tenant_banks": "db_role = current_user",
    "tenant_collections": "db_role = current_user",
}


if __name__ == "__main__":
    init_db(config.OWNER_DSN, config.READER_PASSWORD, config.TENANT_PASSWORD, reset="--reset" in sys.argv)
    print("Database schema, read-only roles and row-level security are in place.")
