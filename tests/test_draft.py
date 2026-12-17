"""What the application takes from a draft: ids, and nothing else. No database, no model."""

from __future__ import annotations

from sample_results import NIM_INTERBANK, NIM_RCB, PASSAGE, SEARCH_RESULT, TREND, book_of

from bankassist.compose import body_lines
from bankassist.draft import read_draft


def shown(draft: str, *results) -> list[str]:
    book = book_of(*results)
    reading = read_draft(draft, book)
    assert reading.problems == [], reading.problems
    return body_lines(reading, book)


def test_figure_ids_are_all_that_is_taken_from_a_draft_about_figures() -> None:
    reading = read_draft("{F2} {F1}", book_of(TREND))
    assert (reading.figure_ids, reading.passage_ids, reading.problems) == (["F1", "F2"], [], [])  # order is the tools', not the model's
    assert read_draft("The answer is [F2], then {F2} again.", book_of(TREND)).figure_ids == ["F2"]


# Each of these drafts was accepted word for word before 2026-12-17. Now none of its words is shown.
TAMPERED = {
    "reversed conclusion": "InterBank's net interest margin was {F1} and RCB Bank's was {F2}, so RCB Bank had the higher net interest margin.",
    "figures swapped between banks": "InterBank's net interest margin was {F2} and RCB Bank's was {F1}.",
    "wrong metric named": "InterBank's return on equity was {F1}, and RCB Bank's was {F2}.",
    "a typed number that equals a count in the results": "InterBank's margin was {F1}, which is 1% above RCB Bank's {F2}.",
    "a typed year used as an amount": "InterBank's margin was {F1} against {F2}, and its profit was $2026 thousand.",
}


def test_words_written_around_a_figure_id_never_reach_the_answer() -> None:
    honest = shown("{F1} {F2}", NIM_INTERBANK, NIM_RCB)
    assert honest[2].startswith("Net interest margin, quarter ending 2026-09-30, from highest to lowest: InterBank,")
    for draft in TAMPERED.values():
        assert shown(draft, NIM_INTERBANK, NIM_RCB) == honest


def test_a_wrong_direction_word_is_replaced_by_the_sign_of_the_figure() -> None:
    assert shown("Return on assets rose sharply by {F3}.", TREND)[0].endswith("down 0.23 percentage points [F3].")


def test_a_figure_id_that_does_not_exist_is_a_problem() -> None:
    assert read_draft("{F9}", book_of(TREND)).problems == ["these figure ids do not exist: ['F9']"]


def test_a_passage_id_the_search_did_not_return_is_ignored() -> None:
    assert read_draft("Return on assets was {F2} [P1].", book_of(TREND)).passage_ids == []


def test_a_document_answer_is_the_passage_quoted_whole_and_the_models_sentence_is_dropped() -> None:
    lines = shown("A loan is nonaccrual after {N1} days in default [P1].", SEARCH_RESULT)
    assert lines == [f'"{PASSAGE["text"]}" [P1]']


def test_a_paraphrase_cannot_contradict_the_figures_or_drop_a_condition() -> None:
    """The second review's attack: correct figures, then a cited sentence that contradicts them."""
    draft = "{F1} {F2}\nRCB Bank had the higher net interest margin [P1]."
    lines = shown(draft, NIM_INTERBANK, NIM_RCB, SEARCH_RESULT)
    assert "from highest to lowest: InterBank" in lines[2]
    assert lines[3] == f'"{PASSAGE["text"]}" [P1]' and not any("RCB Bank had the higher" in line for line in lines)


def test_a_draft_with_nothing_usable_is_a_problem() -> None:
    assert read_draft("Johnson Bank is doing well.", book_of(TREND)).problems == ["the draft names no figure id and cites no passage"]
