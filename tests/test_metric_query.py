"""Request validation, the SQL that is built, and the arithmetic. No database."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from bankassist.metric_query import InvalidRequest, MetricRequest, build_query, compute, validate
from bankassist.metrics import load_metrics

METRICS = load_metrics()
Q3 = date(2026, 9, 30)


def request(**changes) -> MetricRequest:
    base = {"metric": "return_on_assets", "quarters": (Q3,), "certs": (20296,), "state": None}
    return MetricRequest(**{**base, **changes})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"metric": "tier_one_capital"}, "unknown metric"),
        ({"metric": "asset; DROP TABLE financials"}, "unknown metric"),
        ({"state": "WI"}, "either bank certificate numbers or a state"),
        ({"certs": ()}, "either bank certificate numbers or a state"),
        ({"certs": (), "state": "IA"}, "state must be one of"),
        ({"certs": (), "state": "WI' OR '1'='1"}, "state must be one of"),
        ({"certs": ("20296",)}, "positive whole numbers"),
        ({"certs": (-5,)}, "positive whole numbers"),
        ({"certs": (7, 7)}, "different certificate numbers"),
        ({"certs": tuple(range(1, 402))}, "at most 400"),
        ({"quarters": ()}, "1 to 12 quarter ends"),
        ({"quarters": tuple([Q3] * 13)}, "1 to 12 quarter ends"),
        ({"quarters": (date(2026, 9, 29),)}, "not a quarter-end date"),
        ({"quarters": ("2026-09-30",)}, "not a quarter-end date"),
    ],
)
def test_requests_off_the_menu_are_refused(changes: dict, message: str) -> None:
    with pytest.raises(InvalidRequest, match=message):
        validate(request(**changes), METRICS)


def test_a_valid_request_returns_its_metric() -> None:
    assert validate(request(), METRICS).name == "return_on_assets"
    assert validate(request(certs=(), state="OK"), METRICS).numerator == "NETINCA"


def test_the_sql_holds_column_names_only_and_values_travel_as_parameters() -> None:
    metric = validate(request(), METRICS)
    query, params = build_query(metric, request(certs=(20296, 27210)))
    assert query.as_string(None) == (
        'SELECT f.repdte, sum(f."netinca"), sum(f."asset5"), count(*),'
        ' count(*) FILTER (WHERE f."netinca" IS NOT NULL AND f."asset5" IS NOT NULL)'
        " FROM financials f"
        " WHERE f.repdte = ANY(%s) AND f.cert = ANY(%s)"
        " GROUP BY f.repdte"
    )
    assert params == [[Q3], [20296, 27210]]


def test_a_state_request_selects_banks_by_state_and_an_amount_has_no_denominator() -> None:
    state_request = request(metric="total_assets", certs=(), state="WI")
    query, params = build_query(validate(state_request, METRICS), state_request)
    text = query.as_string(None)
    assert 'sum(f."asset"), NULL, count(*)' in text
    assert "f.cert IN (SELECT cert FROM institutions WHERE stalp = %s)" in text
    assert params == [[Q3], "WI"]


def test_ratio_arithmetic_rounds_half_up_to_the_metrics_decimals() -> None:
    roa = METRICS.metrics["return_on_assets"]
    assert compute(roa, Decimal("1047.9738"), Decimal("269879.75")) == (Decimal("0.39"), None)
    assert compute(roa, Decimal("125"), Decimal("100000")) == (Decimal("0.13"), None)  # 0.125 -> 0.13
    assert compute(roa, Decimal("-125"), Decimal("100000")) == (Decimal("-0.13"), None)


def test_a_tiny_negative_is_reported_as_zero_not_minus_zero() -> None:
    rate = METRICS.metrics["net_charge_off_rate"]
    value, _ = compute(rate, Decimal("-413.323"), Decimal("10133599"))
    assert str(value) == "0.00"


def test_a_zero_denominator_gives_no_value_and_a_reason() -> None:
    rate = METRICS.metrics["net_charge_off_rate"]
    assert compute(rate, Decimal("0"), Decimal("0")) == (None, "not defined: average total loans and leases is zero")


def test_an_amount_is_the_total_itself() -> None:
    assets = METRICS.metrics["total_assets"]
    assert compute(assets, Decimal("12539714"), None) == (Decimal("12539714"), None)
