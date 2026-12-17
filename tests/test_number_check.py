"""What counts as a number, and the last check before an answer is shown. No database, no model."""

from __future__ import annotations

from sample_results import DEPOSITS_GROWTH, NIM_INTERBANK, NIM_OKLAHOMA, NIM_RCB, SEARCH_RESULT, TREND, book_of

from bankassist.agent_steps import _final_check
from bankassist.draft import Reading, read_draft
from bankassist.number_check import missing_from, numbers_in, numbers_in_results


def test_what_counts_as_a_number() -> None:
    assert numbers_in("ROA was 1.30% and assets were $7,194,646 thousand") == ["1.30", "7194646"]
    assert numbers_in("figure F1, field ASSET5, in Q3, version risview_2026") == []
    assert numbers_in("1st National Bank") == ["1"]
    assert numbers_in("at 2026-09-30, and in 2026, about .5 or 12x") == ["2026-09-30", "2026", "5", "12"]


def test_numbers_are_collected_from_every_part_of_a_tool_result() -> None:
    known = numbers_in_results([TREND])
    assert {"1.30", "1.07", "0.23", "2026-06-30", "20296"} <= known
    assert missing_from("It was 1.07% at 2026-09-30, against a peer median of 0.95%", known) == ["0.95"]


def test_every_number_in_every_statement_code_writes_is_found_in_the_tool_results() -> None:
    book = book_of(TREND, NIM_INTERBANK, NIM_RCB, NIM_OKLAHOMA, DEPOSITS_GROWTH)
    everything = Reading(figure_ids=list(book.facts))
    assert _final_check(everything, book) is None


def test_the_lines_under_the_answer_are_checked_as_well() -> None:
    book = book_of(TREND, SEARCH_RESULT)
    assert _final_check(read_draft("{F2}\nNonaccrual after {N1} days [P1].", book), book) is None
    changed = book.definitions["return_on_assets"]["definition"] + " Typically above 1.25 percent."
    book.definitions["return_on_assets"] = {**book.definitions["return_on_assets"], "definition": changed}  # as if a fault had changed it
    assert _final_check(read_draft("{F2}", book), book) == "the final text contains numbers that are in no tool result: ['1.25']"


def test_a_quotation_must_be_word_for_word_a_passage_the_search_returned() -> None:
    book = book_of(TREND, SEARCH_RESULT)
    assert _final_check(read_draft("Nonaccrual after {N1} days [P1].", book), book) is None
    # As if a fault had changed the stored text: 1.07 is in a tool result, but not in that passage.
    book.passages["P1"] = {**book.passages["P1"], "text": "Nonaccrual when return on assets falls under 1.07 percent."}
    assert _final_check(Reading(passage_ids=["P1"]), book) == "a quotation is not word for word a passage the search returned"
