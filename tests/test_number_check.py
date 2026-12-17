"""The number post-check, on small examples. No database, no model."""

from __future__ import annotations

from sample_results import TREND, metric_result, value

from bankassist.compose import compose
from bankassist.facts import FactBook
from bankassist.number_check import iso_dates, numbers_in, typed_numbers, unverified_numbers


def book_with(result: dict) -> FactBook:
    book = FactBook()
    book.add("get_metric", result)
    return book


def test_what_counts_as_a_number() -> None:
    assert numbers_in("ROA was 1.30% and assets were $7,194,646 thousand") == ["1.30", "7194646"]
    assert numbers_in("figure F1, field ASSET5, in Q3, version risview_2026") == []
    assert numbers_in("1st National Bank") == ["1"]
    assert numbers_in("at 2026-09-30, and in 2026, about .5 or 12x") == ["2026-09-30", "2026", "5", "12"]


def test_a_draft_that_uses_only_placeholders_and_dates_is_clean() -> None:
    draft = "Johnson Bank's return on assets fell from {F1} at 2026-06-30 to {F2} at 2026-09-30."
    assert typed_numbers(draft, [TREND]) == []


def test_a_figure_typed_by_the_model_is_caught_even_when_it_is_the_right_value() -> None:
    assert typed_numbers("Johnson Bank's return on assets was 1.07%.", [TREND]) == ["1.07"]
    assert typed_numbers("It fell by 0.23 points, or about 18 percent.", [TREND]) == ["0.23", "18"]


def test_the_model_may_type_certificate_numbers_counts_and_years_from_the_results() -> None:
    draft = "Over the 2 quarters to 2026-09-30, Johnson Bank (certificate 20296) reported {F2} for 2026."
    assert typed_numbers(draft, [TREND]) == []


def test_a_date_in_words_is_rewritten_and_then_checked_like_any_other() -> None:
    assert iso_dates("At September 30, 2026 it was {F2}.") == "At 2026-09-30 it was {F2}."
    assert iso_dates("On 30th June 2026 and June 30th, 2026.") == "On 2026-06-30 and 2026-06-30."
    assert typed_numbers(iso_dates("At September 30, 2026 it was {F2}."), [TREND]) == []
    assert typed_numbers(iso_dates("At December 31, 2026 it was {F2}."), [TREND]) == ["2026-12-31"]  # not a loaded date
    assert typed_numbers("By day 30 it was {F2}.", [TREND]) == ["30"]  # a bare day number is still a typed number


def test_every_number_in_a_composed_answer_is_found_in_the_tool_results() -> None:
    book = book_with(TREND)
    final = compose("It fell by {F3}, from {F1} to {F2}.", book)
    assert "1.30% [F1]" in final and "-0.23 percentage points [F3]" in final
    assert unverified_numbers(final, book.results) == []


def test_a_number_that_no_tool_returned_is_flagged_in_the_final_text() -> None:
    book = book_with(TREND)
    final = compose("It was {F2}.", book) + "\nPeer median: 0.95%"
    assert unverified_numbers(final, book.results) == ["0.95"]


def test_amounts_are_shown_with_commas_and_still_match() -> None:
    assets = {"name": "total_assets", "label": "Total assets", "definition": "Everything the bank owns.",
              "formula": "sum(ASSET)", "unit": "usd_thousands", "grain": "one bank, one quarter end"}
    book = book_with(metric_result([value("2026-09-30", "7194646")], metric=assets))
    final = compose("Total assets were {F1}.", book)
    assert "$7,194,646 thousand [F1]" in final
    assert unverified_numbers(final, book.results) == []
