"""How the model's ways of writing ids are put into one form. No database, no model."""

from __future__ import annotations

from bankassist.citation_check import CITATION, FIGURE_ID, tidy


def test_passage_ids_in_braces_or_lists_are_put_into_one_form() -> None:
    assert tidy("It is nonaccrual {P2}. See both [P1, P3].") == "It is nonaccrual [P2]. See both [P1] [P3]."


def test_figure_ids_are_found_in_braces_or_brackets() -> None:
    assert FIGURE_ID.findall("{F1} and [F12]") == ["F1", "F12"]
    assert CITATION.findall(tidy("{P1} [P2, P4]")) == ["P1", "P2", "P4"]
