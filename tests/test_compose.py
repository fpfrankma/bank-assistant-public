"""How the final answer is put together from a draft and the fact book."""

from __future__ import annotations

from sample_results import TREND, metric_result, value

from bankassist.compose import compose, placeholders_in
from bankassist.facts import FactBook


def trend_book() -> FactBook:
    book = FactBook()
    book.add("get_metric", TREND)
    return book


def test_every_used_figure_gets_its_metric_bank_quarter_definition_and_source() -> None:
    final = compose("Return on assets was {F2}.", trend_book())
    assert final.splitlines()[0] == "Return on assets was 1.07% [F2]."
    assert "[F2] Return on assets: 1.07% | Johnson Bank, Racine, WI (FDIC certificate 20296) | quarter ending 2026-09-30" in final
    assert "Return on assets: Net income for the year to date" in final
    assert "Formula: 100 * sum(NETINCA) / sum(ASSET5)." in final
    assert "data version risview_20261119164126; metric definitions version abc123def456" in final


def test_only_the_figures_the_draft_used_are_listed() -> None:
    final = compose("Return on assets was {F2}.", trend_book())
    assert "[F1]" not in final and "[F3]" not in final


def test_a_unit_or_sign_the_model_wrote_next_to_a_placeholder_is_dropped() -> None:
    book = trend_book()
    assert compose("It was {F2}%.", book).startswith("It was 1.07% [F2].")
    assert compose("It was {F2} percent.", book).startswith("It was 1.07% [F2].")
    assert compose("It changed by -{F3} percentage points.", book).startswith("It changed by -0.23 percentage points [F3].")


def test_a_figure_that_is_not_available_says_so_with_the_reason() -> None:
    book = FactBook()
    book.add("get_metric", metric_result([value("2026-09-30", None, "not defined: average total loans and leases is zero")]))
    final = compose("The rate was {F1}.", book)
    assert final.splitlines()[0] == "The rate was not available [F1]."
    assert "not available (not defined: average total loans and leases is zero)" in final


def test_the_model_is_shown_ids_and_values_but_not_units_or_internal_totals() -> None:
    shown = FactBook().add("get_metric", TREND)
    assert shown["figures"] == [
        {"id": "F1", "quarter_end": "2026-06-30", "value": "1.30", "note": None},
        {"id": "F2", "quarter_end": "2026-09-30", "value": "1.07", "note": None},
        {"id": "F3", "what": "change from 2026-06-30 to 2026-09-30", "value": "-0.23"},
    ]
    assert "numerator_total" not in str(shown) and "unit" not in str(shown)


def test_placeholders_are_listed_once_in_order_of_first_use() -> None:
    assert placeholders_in("{F2} then {F1} then {F2}") == ["F2", "F1"]
