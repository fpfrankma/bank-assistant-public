"""Row-level security: a tenant's own database role sees only that tenant's rows. Needs the loaded database."""

from __future__ import annotations

import psycopg
import pytest

from bankassist import config
from bankassist.permissions import load_caller

pytestmark = pytest.mark.db


@pytest.fixture(params=["wisconsin_desk", "regional_desk"])
def tenant(request, reader):
    try:
        conn = psycopg.connect(config.tenant_dsn(request.param), connect_timeout=3, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("no tenant role: run python -m bankassist.initdb")
    with conn:
        yield load_caller(request.param), conn


def test_a_tenants_role_sees_exactly_its_own_banks_and_their_figures(tenant) -> None:
    caller, conn = tenant
    seen = {row[0] for row in conn.execute("SELECT cert FROM institutions")}
    assert seen == set(caller.banks)
    assert {row[0] for row in conn.execute("SELECT DISTINCT cert FROM financials")} == set(caller.banks)


def test_a_query_that_names_another_tenants_bank_gets_nothing(tenant, reader) -> None:
    caller, conn = tenant
    other = reader.execute("SELECT cert FROM institutions WHERE NOT (cert = ANY(%s)) LIMIT 1", (list(caller.banks),)).fetchone()[0]
    assert conn.execute("SELECT count(*) FROM financials WHERE cert = %s", (other,)).fetchone()[0] == 0
    assert reader.execute("SELECT count(*) FROM financials WHERE cert = %s", (other,)).fetchone()[0] == 12


def test_a_tenants_role_sees_only_passages_in_its_collections(tenant) -> None:
    caller, conn = tenant
    collections = {row[0] for row in conn.execute("SELECT DISTINCT d.collection FROM chunks c JOIN documents d USING (doc_id)")}
    assert collections == set(caller.collections)


def test_a_tenants_role_cannot_write(tenant, refused_write, reader) -> None:
    """Runs against the loaded database, so the probe touches no row and is rolled back (see refused_write)."""
    _, conn = tenant
    before = reader.execute("SELECT count(*) FROM financials").fetchone()[0]
    for statement in ("DELETE FROM financials WHERE false", "UPDATE financials SET asset = 0 WHERE false"):
        refused_write(conn, statement)
    assert reader.execute("SELECT count(*) FROM financials").fetchone()[0] == before
