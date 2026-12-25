"""Work out a figure straight from the stored FDIC columns, for the evaluator.

This is deliberately a second, separate way to get each figure. It does not
use metrics.yaml or metric_query.py. For one bank it reads the ratio the FDIC
itself published (or the raw amount). For a state or a group it adds up the
amounts and divides, with the formulas written out again here.

The evaluator uses it twice: to check the expected figures in the golden set,
and to check any other figure an answer states.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

PUBLISHED = {  # metric -> the FDIC's own column for one bank
    "total_assets": "asset", "total_deposits": "dep", "total_loans": "lnlsgr",
    "loan_to_deposit_ratio": "lnlsdepr", "net_interest_margin": "nimy", "return_on_assets": "roa",
    "return_on_equity": "roe", "noncurrent_loans_ratio": "nclnlsr", "net_charge_off_rate": "ntlnlsr",
    "efficiency_ratio": "eeffr",
}
TOTALS = {  # metric -> (numerator column, denominator column) for a group
    "loan_to_deposit_ratio": ("lnlsnet", "dep"), "net_interest_margin": ("nima", "ernast5"),
    "return_on_assets": ("netinca", "asset5"), "return_on_equity": ("netinca", "eq5"),
    "noncurrent_loans_ratio": ("nclnls", "lnlsgrj"), "net_charge_off_rate": ("ntlnlsa", "lnlsgr5"),
    "efficiency_ratio": ("eeff", "ieff"),
}
AMOUNTS = {"total_assets", "total_deposits", "total_loans"}
LABELS = {  # how each metric is named in an answer, written out again so a wrong label in metrics.yaml is caught
    "total assets": "total_assets", "total deposits": "total_deposits", "total loans": "total_loans",
    "loan-to-deposit ratio": "loan_to_deposit_ratio", "net interest margin": "net_interest_margin",
    "return on assets": "return_on_assets", "return on equity": "return_on_equity",
    "noncurrent loans ratio": "noncurrent_loans_ratio", "net charge-off rate": "net_charge_off_rate",
    "efficiency ratio": "efficiency_ratio",
}


def _round(value: Decimal, places: str) -> Decimal:
    rounded = value.quantize(Decimal(places), rounding=ROUND_HALF_UP)
    return abs(rounded) if rounded == 0 else rounded


def figure(conn, metric: str, certs: list[int], quarter: str) -> Decimal | None:
    """The value of one metric for these banks at one quarter end, or None if it is not defined."""
    present = conn.execute("SELECT count(*) FROM financials WHERE cert = ANY(%s) AND repdte = %s", (certs, quarter)).fetchone()[0]
    if present < len(set(certs)):
        return None  # a bank with no report for the quarter: no total
    if metric in AMOUNTS:
        total, given = conn.execute(
            f"SELECT sum({PUBLISHED[metric]}), count({PUBLISHED[metric]}) FROM financials"
            " WHERE cert = ANY(%s) AND repdte = %s", (certs, quarter)
        ).fetchone()
        return None if total is None or given < present else _round(total, "1")  # one bank's amount is missing: no total
    numerator, denominator = TOTALS[metric]
    top, bottom, given = conn.execute(
        f"SELECT sum({numerator}), sum({denominator}), count(*) FILTER (WHERE {numerator} IS NOT NULL AND {denominator} IS NOT NULL)"
        " FROM financials WHERE cert = ANY(%s) AND repdte = %s",
        (certs, quarter),
    ).fetchone()
    if not bottom or given < present:
        return None  # zero: the FDIC publishes 0 here and this project says "not defined". None: nothing is loaded
    if len(certs) == 1 and metric != "return_on_equity":
        # One bank: take the FDIC's published ratio. (ROE is published already rounded, so it is recomputed.)
        published = conn.execute(
            f"SELECT {PUBLISHED[metric]} FROM financials WHERE cert = %s AND repdte = %s", (certs[0], quarter)
        ).fetchone()[0]
        return None if published is None else _round(published, "0.01")
    return _round(Decimal(100) * top / bottom, "0.01")


def banks_in_state(conn, state: str, visible: frozenset[int]) -> list[int]:
    rows = conn.execute("SELECT cert FROM institutions WHERE stalp = %s ORDER BY cert", (state,)).fetchall()
    return [row[0] for row in rows if row[0] in visible]

