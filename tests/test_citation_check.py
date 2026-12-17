"""No citation, no claim. No database, no model."""

from __future__ import annotations

from bankassist.citation_check import sentences, tidy


def test_citation_habits_are_put_into_one_form() -> None:
    assert tidy("It is nonaccrual. [P1] It stays so {P2}.") == "It is nonaccrual [P1]. It stays so [P2]."
    assert tidy("See both [P1, P3].") == "See both [P1] [P3]."


def test_a_short_fragment_is_read_with_the_sentence_after_it() -> None:
    assert sentences("Yes. The loan is nonaccrual [P1].") == ["Yes. The loan is nonaccrual [P1]."]


def test_an_abbreviation_does_not_end_a_sentence() -> None:
    claim = "The change follows accounting guidance under U.S. generally accepted accounting principles (U.S. GAAP) [P1]."
    assert sentences(claim) == [claim]


def test_figure_ids_stand_by_themselves_however_short() -> None:
    assert sentences("{F1} {F2}\nThe loan is nonaccrual after a while [P1].") == ["{F1} {F2}", "The loan is nonaccrual after a while [P1]."]


def test_each_line_of_a_list_is_its_own_sentence() -> None:
    draft = "- Past due loans are reported in the schedule [P1]\n- Nonaccrual loans are never restored"
    assert sentences(draft)[1] == "- Nonaccrual loans are never restored"
