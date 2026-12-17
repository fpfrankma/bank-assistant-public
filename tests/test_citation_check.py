"""No citation, no claim. No database, no model."""

from __future__ import annotations

from bankassist.citation_check import citations_in, misplaced_numbers, tidy, uncited_sentences


def test_citation_habits_are_put_into_one_form() -> None:
    assert tidy("It is nonaccrual. [P1] It stays so {P2}.") == "It is nonaccrual [P1]. It stays so [P2]."
    assert tidy("See both [P1, P3].") == "See both [P1] [P3]."


def test_a_sentence_with_a_figure_or_a_passage_passes() -> None:
    assert uncited_sentences("Return on assets was {F1} at 2026-09-30. A loan is noncurrent when past due [P2].") == []


def test_a_sentence_with_neither_is_reported() -> None:
    draft = "Return on assets was {F1}. That is a strong result for a bank of its size."
    assert uncited_sentences(draft) == ["That is a strong result for a bank of its size."]


def test_a_short_fragment_is_read_with_the_sentence_after_it() -> None:
    assert uncited_sentences("Yes. The loan is nonaccrual [P1].") == []
    assert uncited_sentences("Yes. The loan is nonaccrual.") == ["Yes. The loan is nonaccrual."]


def test_each_line_of_a_list_needs_its_own_citation() -> None:
    draft = "- Past due loans are reported in the schedule [P1]\n- Nonaccrual loans are never restored"
    assert uncited_sentences(draft) == ["- Nonaccrual loans are never restored"]


def test_a_passage_number_must_sit_in_a_sentence_that_cites_its_passage() -> None:
    owner = {"N1": "P1", "N2": "P2"}
    assert misplaced_numbers("Charged off after {N1} days [P1].", owner) == []
    assert misplaced_numbers("Charged off after {N1} days [P2].", owner) == ["N1"]
    assert misplaced_numbers("Charged off after {N1} days [P1]. Or after {N2} days [P1].", owner) == ["N2"]


def test_citations_are_listed_once_in_order() -> None:
    assert citations_in("A [P2]. B [P1]. C [P2].") == ["P2", "P1"]
