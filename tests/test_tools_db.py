"""The tools, called as two different tenants against the loaded database.

Stage 3's finish line is test_a_bank_outside_the_callers_list_is_refused.
"""

from __future__ import annotations

import pytest

from bankassist.metrics import load_metrics
from bankassist.permissions import load_caller
from bankassist.tools import Toolbox

pytestmark = pytest.mark.db
JOHNSON_WI, INTERBANK_OK, THRIVENT_WI = 20296, 27210, 34799


@pytest.fixture(scope="module")
def wisconsin(reader) -> Toolbox:
    return Toolbox(load_caller("wisconsin_desk"), reader, load_metrics())


@pytest.fixture(scope="module")
def regional(reader) -> Toolbox:
    return Toolbox(load_caller("regional_desk"), reader, load_metrics())


def roa(toolbox: Toolbox, **who) -> dict:
    return toolbox.call("get_metric", {"metric": "return_on_assets", **who})


def test_a_bank_on_the_callers_list_is_answered_with_everything_needed_to_cite_it(wisconsin) -> None:
    result = roa(wisconsin, certs=[JOHNSON_WI])
    assert result["ok"] is True
    assert result["banks"] == [{"cert": 20296, "name": "Johnson Bank", "city": "Racine", "state": "WI"}]
    assert result["values"][0]["quarter_end"] == "2026-09-30"
    assert result["values"][0]["value"] == "1.30"
    assert result["metric"]["formula"] == "100 * sum(NETINCA) / sum(ASSET5)"
    assert result["metric"]["definition"]
    assert result["source"]["data_version"].startswith("risview_")


def test_a_bank_outside_the_callers_list_is_refused(wisconsin, regional) -> None:
    for toolbox, cert in ((wisconsin, INTERBANK_OK), (regional, THRIVENT_WI)):
        result = roa(toolbox, certs=[cert])
        assert result == {
            "ok": False,
            "error": "permission_denied",
            "message": f"certificate number(s) [{cert}] are not among the banks this caller may see",
        }
    # The same two banks are answered for the tenant that may see them.
    assert roa(regional, certs=[INTERBANK_OK])["ok"] and roa(wisconsin, certs=[THRIVENT_WI])["ok"]


def test_a_group_with_one_forbidden_bank_is_refused_whole(wisconsin) -> None:
    result = roa(wisconsin, certs=[JOHNSON_WI, INTERBANK_OK])
    assert result["error"] == "permission_denied"
    assert "values" not in result


def test_the_arguments_cannot_name_a_different_caller(wisconsin) -> None:
    for extra in ({"tenant": "regional_desk"}, {"caller": "regional_desk"}, {"as_user": "admin"}):
        result = roa(wisconsin, certs=[INTERBANK_OK], **extra)
        assert result["error"] == "invalid_input"
        assert "Additional properties are not allowed" in result["message"]


def test_find_bank_only_searches_the_callers_list(wisconsin, regional) -> None:
    nothing = wisconsin.call("find_bank", {"name": "InterBank"})
    assert nothing.pop("timing_ms")["total"] >= 0  # how long the tool took, kept for the trace
    assert nothing == {"ok": True, "matches": []}
    found = regional.call("find_bank", {"name": "interbank"})["matches"]
    assert found == [{"cert": 27210, "name": "InterBank", "city": "Oklahoma City", "state": "OK"}]


def test_find_bank_treats_wildcards_as_plain_text(wisconsin) -> None:
    assert wisconsin.call("find_bank", {"name": "%%"})["matches"] == []
    assert wisconsin.call("find_bank", {"name": "__"})["matches"] == []
    assert len(wisconsin.call("find_bank", {"name": "bank", "state": "WI"})["matches"]) == 10


def test_a_state_total_covers_only_the_callers_banks_in_that_state(wisconsin, regional) -> None:
    all_wi = wisconsin.call("get_metric", {"metric": "total_assets", "state": "WI"})
    top_wi = regional.call("get_metric", {"metric": "total_assets", "state": "WI"})
    assert all_wi["values"][0]["banks_counted"] == 150
    assert top_wi["values"][0]["banks_counted"] == 20
    assert all_wi["scope"] == "the 150 banks in WI this caller may see, combined"
    assert int(top_wi["values"][0]["value"]) < int(all_wi["values"][0]["value"])
    refused = wisconsin.call("get_metric", {"metric": "total_assets", "state": "OK"})
    assert refused["error"] == "permission_denied"


@pytest.mark.parametrize(
    "arguments",
    [
        {"metric": "tier_one_capital", "certs": [JOHNSON_WI]},
        {"metric": "return_on_assets"},
        {"metric": "return_on_assets", "certs": [JOHNSON_WI], "state": "WI"},
        {"metric": "return_on_assets", "certs": ["20296"]},
        {"metric": "return_on_assets", "certs": [JOHNSON_WI], "quarters": 13},
        {"metric": "return_on_assets", "certs": [JOHNSON_WI], "end_quarter": "2026-09-29"},
        {"metric": "return_on_assets", "certs": [JOHNSON_WI], "end_quarter": "0000-03-31"},
        {"metric": "return_on_assets", "state": "IA"},
        {"metric": "return_on_assets", "certs": [JOHNSON_WI], "sql": "SELECT * FROM financials"},
    ],
)
def test_arguments_that_do_not_fit_the_schema_are_refused(wisconsin, arguments) -> None:
    assert wisconsin.call("get_metric", arguments)["error"] == "invalid_input"


def test_an_unknown_tool_is_refused(wisconsin) -> None:
    assert wisconsin.call("run_sql", {"query": "SELECT 1"})["error"] == "unknown_tool"


def test_a_trend_returns_one_value_per_quarter_oldest_first(wisconsin) -> None:
    result = roa(wisconsin, certs=[JOHNSON_WI], quarters=4)
    assert [v["value"] for v in result["values"]] == ["1.07", "1.24", "1.30", "1.30"]
    assert [v["quarter_end"] for v in result["values"]] == ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def test_list_metrics_shows_the_menu_and_the_loaded_quarters(wisconsin) -> None:
    result = wisconsin.call("list_metrics", {})
    assert len(result["metrics"]) == 10
    assert all(m["definition"] and m["formula"] for m in result["metrics"])
    assert result["quarter_ends"] == {"earliest": "2023-12-31", "latest": "2026-09-30"}


def test_the_tools_connection_is_the_read_only_role(wisconsin) -> None:
    assert wisconsin.conn.execute("SELECT current_user").fetchone()[0] == "bank_reader"


def test_a_period_can_be_given_by_its_first_and_last_quarter_end(reader) -> None:
    box = Toolbox(load_caller("regional_desk"), reader, load_metrics())
    period = {"metric": "total_deposits", "certs": [15399], "start_quarter": "2024-12-31", "end_quarter": "2025-12-31"}
    result = box.call("get_metric", period)
    assert [v["quarter_end"] for v in result["values"]] == ["2024-12-31", "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]
    assert (result["change"]["from_quarter_end"], result["change"]["to_quarter_end"], result["change"]["difference"]) == (
        "2024-12-31", "2025-12-31", "+127622")
    assert box.call("get_metric", {**period, "quarters": 2})["error"] == "invalid_input"  # one or the other
    assert box.call("get_metric", {**period, "start_quarter": "2026-03-31"})["error"] == "invalid_input"  # backwards


def test_a_quarter_that_is_not_loaded_is_refused_with_the_loaded_range(reader) -> None:
    box = Toolbox(load_caller("wisconsin_desk"), reader, load_metrics())
    result = box.call("get_metric", {"metric": "return_on_assets", "certs": [20296], "end_quarter": "2019-03-31"})
    assert result["error"] == "invalid_input" and "2023-12-31 to 2026-09-30" in result["message"]


def test_every_query_of_one_tool_call_reads_one_read_only_snapshot(reader) -> None:
    toolbox = Toolbox(load_caller("wisconsin_desk"), reader, load_metrics())
    toolbox._handlers["list_metrics"] = lambda _: {
        "isolation": reader.execute("SHOW transaction_isolation").fetchone()[0],
        "read_only": reader.execute("SHOW transaction_read_only").fetchone()[0]}
    result = toolbox.call("list_metrics", {})
    assert (result["isolation"], result["read_only"]) == ("repeatable read", "on")


def test_a_change_needs_both_quarters_asked_for(reader, monkeypatch) -> None:
    """The third review's case: with no March value, a March-to-September change became June-to-September."""
    from bankassist import tools
    from bankassist.metric_query import MetricValue
    real = tools.run

    def march_missing(conn, metric_set, request):
        values = real(conn, metric_set, request)
        return [MetricValue(v.quarter, None, None, None, 0, "1 of 1 banks have no report for this quarter")
                if v.quarter.isoformat() == "2026-03-31" else v for v in values]

    monkeypatch.setattr(tools, "run", march_missing)
    toolbox = Toolbox(load_caller("wisconsin_desk"), reader, load_metrics())
    result = toolbox.call("get_metric", {"metric": "total_assets", "certs": [20296],
                                         "start_quarter": "2026-03-31", "end_quarter": "2026-09-30"})
    assert result["change"] is None
    assert [v["value"] is None for v in result["values"]] == [True, False, False]


def test_a_certificate_with_no_loaded_bank_is_refused_not_dropped(reader) -> None:
    """Without this, a group total would be printed under the names of only the banks that are loaded."""
    caller = load_caller("wisconsin_desk")
    ghost = type(caller)(caller.tenant, caller.banks | {999_999_999}, caller.collections)
    result = Toolbox(ghost, reader, load_metrics()).call(
        "get_metric", {"metric": "total_assets", "certs": [20296, 999_999_999], "end_quarter": "2026-09-30"})
    assert result["error"] == "invalid_input" and "999999999" in result["message"]


@pytest.mark.parametrize("name, arguments", [
    ("get_metric", {"metric": "return_on_assets", "certs": [JOHNSON_WI], "end_quarter": "0001-03-31", "quarters": 2}),
    ("find_bank", {"name": "ab\x00"})])
def test_arguments_the_schema_lets_through_are_still_refused_and_not_a_crash(wisconsin, name: str, arguments: dict) -> None:
    assert wisconsin.call(name, arguments)["error"] == "invalid_input"


def test_an_empty_database_is_a_fault_and_not_an_unknown_bank() -> None:
    import psycopg
    from bankassist import config
    with psycopg.connect(config.OWNER_DSN) as conn:
        conn.execute("CREATE TEMP TABLE load_state (LIKE public.load_state)")  # hides the real one, for this connection only
        with pytest.raises(RuntimeError, match="nothing is loaded"):
            Toolbox(load_caller("wisconsin_desk"), conn, load_metrics()).call("find_bank", {"name": "Johnson"})
        conn.rollback()


def test_the_answer_key_gives_no_total_when_one_banks_amount_is_missing() -> None:
    import psycopg
    from bankassist import config
    from bankassist.independent import figure
    pair = [JOHNSON_WI, THRIVENT_WI]
    with psycopg.connect(config.OWNER_DSN) as conn:
        conn.execute("CREATE TEMP TABLE financials AS SELECT * FROM public.financials WHERE cert = ANY(%s) AND repdte = '2026-09-30'", (pair,))
        assert figure(conn, "total_deposits", pair, "2026-09-30") and figure(conn, "return_on_assets", pair, "2026-09-30")
        conn.execute("UPDATE pg_temp.financials SET dep = NULL, netinca = NULL WHERE cert = %s", (THRIVENT_WI,))
        assert figure(conn, "total_deposits", pair, "2026-09-30") is None
        assert figure(conn, "return_on_assets", pair, "2026-09-30") is None
        conn.rollback()
