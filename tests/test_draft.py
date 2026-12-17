"""What the application takes from a draft, and what it refuses to take. No database, no model."""

from __future__ import annotations

from sample_results import NIM_INTERBANK, NIM_RCB, SEARCH_RESULT, TREND, book_of

from bankassist.compose import body_lines
from bankassist.draft import read_draft


def shown(draft: str, *results) -> list[str]:
    book = book_of(*results)
    reading = read_draft(draft, book)
    assert reading.problems == [], reading.problems
    return body_lines(reading, book)


def test_figure_ids_are_all_that_is_taken_from_a_draft_about_figures() -> None:
    reading = read_draft("{F2} {F1}", book_of(TREND))
    assert (reading.figure_ids, reading.claims, reading.problems) == (["F1", "F2"], [], [])  # order is the tools', not the model's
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


def test_a_passage_id_copied_into_a_figure_answer_is_ignored_when_no_passage_exists() -> None:
    assert read_draft("Return on assets was {F2} [P1].", book_of(TREND)).problems == []


def test_a_conclusion_that_cites_a_passage_that_does_not_exist_is_discarded_like_any_other_prose() -> None:
    draft = "InterBank had {F1}, while RCB Bank had {F2}. RCB Bank had the higher net interest margin [P1]."
    lines = shown(draft, NIM_INTERBANK, NIM_RCB)
    assert len(lines) == 3 and "from highest to lowest: InterBank" in lines[2]


def test_next_to_real_claims_a_sentence_citing_a_passage_that_does_not_exist_blocks_the_draft() -> None:
    reading = read_draft("A loan is nonaccrual after {N1} days [P1]. It is restored within a year [P7].", book_of(SEARCH_RESULT))
    assert reading.problems == ["these sentences cite no passage: ['It is restored within a year [P7].']"]


def test_a_document_claim_is_kept_and_its_number_is_put_back_by_code() -> None:
    lines = shown("A loan is nonaccrual after {N1} days in default [P1].", SEARCH_RESULT)
    assert lines == ["A loan is nonaccrual after 90 days in default [P1]."]


def test_a_document_claim_may_not_contain_a_number_typed_by_the_model() -> None:
    reading = read_draft("A loan is nonaccrual after 90 days in default [P1].", book_of(SEARCH_RESULT))
    assert reading.problems == ["this sentence contains numbers typed by the model: ['90'] (write {N1} where you typed 90)"]
    from_memory = read_draft("A loan is nonaccrual after 120 days in default [P1].", book_of(SEARCH_RESULT))
    assert from_memory.problems == ["this sentence contains numbers typed by the model: ['120']"]


def test_a_passage_id_with_no_sentence_is_not_a_claim() -> None:
    reading = read_draft("{P1}", book_of(SEARCH_RESULT))
    assert "a passage id alone is not an answer" in reading.problems[0]


def test_a_claim_must_cite_a_passage_that_exists_and_owns_the_numbers_it_uses() -> None:
    book = book_of(SEARCH_RESULT)
    assert "these ids do not exist: ['P4']" in read_draft("Loans go nonaccrual sooner [P1] [P4].", book).problems
    assert "these ids do not exist: ['N8']" in read_draft("After {N8} days [P1].", book).problems


def test_next_to_document_claims_a_sentence_with_no_citation_blocks_the_draft() -> None:
    reading = read_draft("A loan is nonaccrual after {N1} days [P1]. Banks dislike this rule.", book_of(SEARCH_RESULT))
    assert reading.problems == ["these sentences cite no passage: ['Banks dislike this rule.']"]


def test_figures_and_claims_are_given_on_separate_lines() -> None:
    lines = shown("{F2}\nA loan is nonaccrual after {N1} days [P1].", TREND, SEARCH_RESULT)
    assert len(lines) == 2 and lines[0].startswith("Return on assets for Johnson Bank") and lines[1].endswith("90 days [P1].")
    mixed = read_draft("Return on assets was {F2}, and loans go nonaccrual after {N1} days [P1].", book_of(TREND, SEARCH_RESULT))
    assert "mixes figure ids with a passage id" in mixed.problems[0]


def test_a_draft_with_nothing_usable_is_a_problem() -> None:
    assert read_draft("Johnson Bank is doing well.", book_of(TREND)).problems == ["the draft names no figure id and cites no passage"]
