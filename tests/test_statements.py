"""The sentences about figures are written by code. No database, no model."""

from __future__ import annotations

from datetime import date

from sample_results import DEPOSITS_GROWTH, NIM, NIM_INTERBANK, NIM_OKLAHOMA, NIM_RCB, TREND, book_of, metric_result, value

from bankassist.statements import rankings, statement


def test_a_value_names_the_metric_the_bank_with_its_certificate_and_the_quarter() -> None:
    fact = book_of(TREND).facts["F2"]
    assert statement(fact) == ("Return on assets for Johnson Bank, Racine, WI (FDIC certificate 20296), "
                               "quarter ending 2026-09-30: 1.07% [F2].")


def test_the_direction_of_a_change_comes_from_its_sign() -> None:
    facts = book_of(TREND, DEPOSITS_GROWTH).facts
    assert statement(facts["F3"]).endswith("from 2026-06-30 to 2026-09-30: down 0.23 percentage points [F3].")
    assert statement(facts["F6"]) == ("Change in total deposits for InterBank (FDIC certificate 27210) and RCB Bank "
                                      "(FDIC certificate 15399) combined, from 2024-12-31 to 2025-12-31: up $985,115 thousand [F6].")
    assert statement(facts["F7"]).startswith("Percent change in total deposits for ") and statement(facts["F7"]).endswith(": up 13.32% [F7].")


def test_no_change_is_said_in_words() -> None:
    flat = metric_result([value("2026-06-30", "1.30"), value("2026-09-30", "1.30")],
                         {"from_quarter_end": "2026-06-30", "to_quarter_end": "2026-09-30", "difference": "+0.00",
                          "difference_unit": "percentage points", "percent_change": None})
    assert statement(book_of(flat).facts["F3"]).endswith(": no change (0.00 percentage points) [F3].")


def test_a_negative_value_keeps_its_minus_sign() -> None:
    loss = metric_result([value("2026-09-30", "-0.52")])
    assert statement(book_of(loss).facts["F1"]).endswith("quarter ending 2026-09-30: -0.52% [F1].")


def test_a_figure_that_is_not_available_says_why() -> None:
    missing = metric_result([value("2026-09-30", None, "not defined: average total loans and leases is zero")])
    assert statement(book_of(missing).facts["F1"]).endswith(
        ": not available (not defined: average total loans and leases is zero) [F1].")


def test_a_state_figure_says_how_many_banks_it_covers() -> None:
    assert statement(book_of(NIM_OKLAHOMA).facts["F1"]) == (
        "Net interest margin for the 20 banks in OK this caller may see, combined, quarter ending 2026-09-30: 4.11% [F1].")


def test_two_figures_for_the_same_metric_and_quarter_are_ranked_by_code() -> None:
    facts = book_of(NIM_RCB, NIM_INTERBANK).facts  # RCB first, to show the order comes from the values
    assert rankings(list(facts.values())) == [
        "Net interest margin, quarter ending 2026-09-30, from highest to lowest: "
        "InterBank, Oklahoma City, OK (FDIC certificate 27210) at 4.88%; "
        "RCB Bank, Claremore, OK (FDIC certificate 15399) at 3.89% [F2] [F1]."]


def test_figures_that_cannot_be_compared_are_not_ranked() -> None:
    other_quarter = metric_result([value("2026-06-30", "3.80")], metric=NIM, banks=NIM_RCB["banks"])
    facts = book_of(NIM_INTERBANK, other_quarter, TREND).facts  # another quarter, another metric, one bank's trend
    assert rankings(list(facts.values())) == []


def test_a_small_change_is_never_written_as_no_change() -> None:
    """The fourth review: deposits fell $1 thousand on $1,000,000 thousand; the percent change rounded to
    0.00 and was written "no change (0.00%)". It now carries the digits it needs."""
    from decimal import Decimal
    from types import SimpleNamespace

    from bankassist.tools import _change
    values = [SimpleNamespace(quarter=date(2026, 3, 31), value=Decimal(1_000_000)),
              SimpleNamespace(quarter=date(2026, 6, 30), value=Decimal(999_999))]
    change = _change(values, "usd_thousands")
    assert change["difference"] == "-1" and change["percent_change"] == "-0.0001"
    exact = _change([values[0], SimpleNamespace(quarter=date(2026, 6, 30), value=Decimal(1_000_000))], "usd_thousands")
    assert exact["percent_change"] == "+0.00"


def test_banks_that_print_the_same_are_not_put_in_an_order() -> None:
    same = metric_result([value("2026-09-30", "3.89")], metric=NIM, banks=NIM_INTERBANK["banks"])
    assert rankings(list(book_of(NIM_RCB, same).facts.values())) == []
