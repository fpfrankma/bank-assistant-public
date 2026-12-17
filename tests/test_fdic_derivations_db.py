"""What the FDIC's derived fields mean, shown on every loaded row.

The FDIC definition file gives most of these fields a title and no
description. Each test here states a relationship and checks it against the
data, so the `checked` notes in metrics.yaml are evidence and not guesses.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

pytestmark = pytest.mark.db


def scalar(reader, query: str):
    return reader.execute(query).fetchone()[0]


@pytest.mark.parametrize(
    ("annualized", "year_to_date"),
    [("netinca", "netinc"), ("nima", "nim"), ("ntlnlsa", "ntlnls")],
)
def test_annualized_fields_are_year_to_date_times_a_fixed_factor(reader, annualized, year_to_date) -> None:
    """Q1 x4, Q2 x2, Q3 x1.3333 (not 4/3), Q4 x1."""
    wrong = scalar(
        reader,
        f"""
        SELECT count(*) FROM financials
        WHERE abs({annualized} - {year_to_date} *
              (CASE extract(quarter FROM repdte) WHEN 1 THEN 4 WHEN 2 THEN 2 WHEN 3 THEN 1.3333 ELSE 1 END)
              ) > 1e-6
        """,
    )
    assert wrong == 0


def test_the_third_quarter_factor_is_not_four_thirds(reader) -> None:
    """Annualizing with 4/3 ourselves would miss the FDIC's figure in every Q3 row with income."""
    differ, q3_rows = reader.execute(
        """
        SELECT count(*) FILTER (WHERE abs(netinca - netinc * 4.0 / 3) > 1e-6), count(*)
        FROM financials WHERE extract(quarter FROM repdte) = 3 AND netinc <> 0
        """
    ).fetchone()
    assert differ == q3_rows > 900


def test_efficiency_ratio_parts(reader) -> None:
    assert scalar(reader, "SELECT count(*) FROM financials WHERE eeff <> nonix - eamintan") == 0
    assert scalar(reader, "SELECT count(*) FROM financials WHERE ieff <> nim + nonii") == 0


def test_adjusted_total_loans_equals_total_loans_in_this_data(reader) -> None:
    assert scalar(reader, "SELECT count(*) FROM financials WHERE lnlsgrj <> lnlsgr") == 0
    assert scalar(reader, "SELECT count(*) FROM financials WHERE lnlsnet > lnlsgr") == 0


@pytest.mark.parametrize("column", ["asset", "eq", "ernast", "lnlsgr"])
def test_cavg5_is_the_average_of_quarter_ends_since_the_previous_december(reader, column) -> None:
    """Checked where the previous December is loaded. The exceptions are banks
    whose balance sheet jumped (a merger is the likely cause); there the FDIC's
    average is the higher one."""
    rows, agree, fdic_higher = reader.execute(
        f"""
        WITH compared AS (
            SELECT f.{column}5 AS published,
                   (SELECT avg(g.{column}) FROM financials g
                     WHERE g.cert = f.cert AND g.repdte <= f.repdte
                       AND g.repdte >= make_date(extract(year FROM f.repdte)::int - 1, 12, 31)) AS plain
            FROM financials f
            WHERE f.repdte > (SELECT min(repdte) FROM financials)
        )
        SELECT count(*),
               count(*) FILTER (WHERE abs(published - plain) <= 0.5),
               count(*) FILTER (WHERE published - plain > 0.5)
        FROM compared
        """
    ).fetchone()
    assert agree + fdic_higher == rows
    assert agree / rows > 0.99


@pytest.mark.parametrize(
    ("published", "numerator", "denominator"),
    [
        ("lnlsdepr", "lnlsnet", "dep"),
        ("nimy", "nima", "ernast5"),
        ("roa", "netinca", "asset5"),
        ("nclnlsr", "nclnls", "lnlsgrj"),
        ("ntlnlsr", "ntlnlsa", "lnlsgr5"),
        ("eeffr", "eeff", "ieff"),
    ],
)
def test_every_published_ratio_is_100_times_numerator_over_denominator(
    reader, published, numerator, denominator
) -> None:
    wrong = scalar(
        reader,
        f"SELECT count(*) FROM financials WHERE {denominator} <> 0"
        f" AND abs({published} - 100.0 * {numerator} / {denominator}) > 1e-9",
    )
    zero_but_published = scalar(
        reader, f"SELECT count(*) FROM financials WHERE {denominator} = 0 AND {published} <> 0"
    )
    assert (wrong, zero_but_published) == (0, 0)


def test_published_roe_is_ours_rounded_to_two_decimals(reader) -> None:
    """The FDIC file gives ROE no formula. NETINCA / EQ5 reproduces it in every row."""
    worst = scalar(reader, "SELECT max(abs(roe - 100.0 * netinca / eq5)) FROM financials")
    assert worst <= Decimal("0.005")
    assert scalar(reader, "SELECT count(*) FROM financials WHERE roe <> round(roe, 2)") == 0
