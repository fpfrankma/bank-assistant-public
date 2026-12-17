"""Turn a validated request (metric, banks, quarter ends) into SQL and a value.

The caller chooses from a menu: a metric name, a set of banks (certificate
numbers, or a state), and quarter ends. This file checks the choice, builds
the one query shape there is, and computes the value from the totals. No part
of the SQL text comes from the caller: column names come from metrics.yaml
(checked against fields.py), and every caller-supplied value is a parameter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import psycopg
from psycopg import sql

from bankassist import config
from bankassist.metrics import Metric, MetricSet

MAX_QUARTERS = config.QUARTERS
MAX_BANKS = config.MAX_BANKS
QUARTER_ENDS = {(3, 31), (6, 30), (9, 30), (12, 31)}


class InvalidRequest(ValueError):
    """The request asks for something that is not on the menu."""


@dataclass(frozen=True)
class MetricRequest:
    metric: str
    quarters: tuple[date, ...]
    certs: tuple[int, ...] = ()  # one bank, or the members of a group
    state: str | None = None  # or: every loaded bank in this state


@dataclass(frozen=True)
class MetricValue:
    quarter: date
    value: Decimal | None  # rounded to the metric's decimals; None if it cannot be computed
    numerator: Decimal | None  # total over the banks
    denominator: Decimal | None  # total over the banks; None for an amount
    banks: int  # how many banks' rows went into the totals
    note: str | None = None  # why value is None

# A total over banks is given only when every bank asked for has a report for that quarter.
# A bank with no row at all would otherwise drop out of the sums without a trace: count(*)
# counts the rows that exist. Seen in the loaded data: none (313 banks x 12 quarters, all present).


def validate(request: MetricRequest, metric_set: MetricSet) -> Metric:
    if request.metric not in metric_set.metrics:
        raise InvalidRequest(f"unknown metric {request.metric!r}")
    metric = metric_set.metrics[request.metric]
    if bool(request.certs) == (request.state is not None):
        raise InvalidRequest("give either bank certificate numbers or a state, not both")
    if request.state is not None:
        if "state" not in metric.dimensions:
            raise InvalidRequest(f"{metric.name} cannot be totalled by state")
        if request.state not in config.STATES:
            raise InvalidRequest(f"state must be one of {config.STATES}")
    else:
        if "bank" not in metric.dimensions:
            raise InvalidRequest(f"{metric.name} cannot be reported for chosen banks")
        if len(request.certs) > MAX_BANKS or len(set(request.certs)) != len(request.certs):
            raise InvalidRequest(f"give at most {MAX_BANKS} different certificate numbers")
        if not all(type(c) is int and c > 0 for c in request.certs):
            raise InvalidRequest("certificate numbers must be positive whole numbers")
    if not 1 <= len(request.quarters) <= MAX_QUARTERS:
        raise InvalidRequest(f"give 1 to {MAX_QUARTERS} quarter ends")
    for quarter in request.quarters:
        if type(quarter) is not date or (quarter.month, quarter.day) not in QUARTER_ENDS:
            raise InvalidRequest(f"{quarter!r} is not a quarter-end date")
    return metric


def build_query(metric: Metric, request: MetricRequest) -> tuple[sql.Composed, list[object]]:
    numerator = sql.Identifier(metric.numerator.lower())
    if metric.denominator is None:
        denominator_total, has_inputs = sql.SQL("NULL"), sql.SQL("f.{} IS NOT NULL").format(numerator)
    else:
        denominator = sql.Identifier(metric.denominator.lower())
        denominator_total = sql.SQL("sum(f.{})").format(denominator)
        has_inputs = sql.SQL("f.{} IS NOT NULL AND f.{} IS NOT NULL").format(numerator, denominator)
    if request.state is not None:
        which_banks = sql.SQL("f.cert IN (SELECT cert FROM institutions WHERE stalp = %s)")
        params: list[object] = [list(request.quarters), request.state]
    else:
        which_banks = sql.SQL("f.cert = ANY(%s)")
        params = [list(request.quarters), list(request.certs)]
    query = sql.SQL(
        "SELECT f.repdte, sum(f.{numerator}), {denominator_total}, count(*),"
        " count(*) FILTER (WHERE {has_inputs})"
        " FROM financials f"
        " WHERE f.repdte = ANY(%s) AND {which_banks}"
        " GROUP BY f.repdte"
    ).format(
        numerator=numerator,
        denominator_total=denominator_total,
        has_inputs=has_inputs,
        which_banks=which_banks,
    )
    return query, params


def run(conn: psycopg.Connection, metric_set: MetricSet, request: MetricRequest) -> list[MetricValue]:
    """One MetricValue per requested quarter, oldest first."""
    metric = validate(request, metric_set)
    query, params = build_query(metric, request)
    rows = {row[0]: row[1:] for row in conn.execute(query, params).fetchall()}
    expected = len(request.certs) if request.certs else conn.execute(
        "SELECT count(*) FROM institutions WHERE stalp = %s", (request.state,)).fetchone()[0]
    results = []
    for quarter in sorted(set(request.quarters)):
        numerator, denominator, banks, complete = rows.get(quarter, (None, None, 0, 0))
        if banks < expected or banks == 0:
            value, note = None, f"{max(expected - banks, 1)} of {max(expected, 1)} banks have no report for this quarter"
        elif complete < banks:
            value, note = None, f"{banks - complete} of {banks} banks have a missing input"
        else:
            value, note = compute(metric, numerator, denominator)
        results.append(MetricValue(quarter, value, numerator, denominator, banks, note))
    return results


def compute(
    metric: Metric, numerator: Decimal, denominator: Decimal | None
) -> tuple[Decimal | None, str | None]:
    """The metric's value from the two totals, rounded half-up to its decimals."""
    if metric.denominator is None:
        raw = numerator
    elif denominator == 0:
        return None, f"not defined: {metric.denominator_name or metric.denominator} is zero"
    else:
        raw = metric.multiply_by * numerator / denominator
    rounded = raw.quantize(Decimal(1).scaleb(-metric.decimals), rounding=ROUND_HALF_UP)
    if rounded == 0:
        rounded = abs(rounded)  # a small negative rounds to -0.00; report it as 0.00
    return rounded, None
