"""Reading the operation and period from a question, and checking the chosen figures. No database, no model.

The phrasings here are written for these tests. Two follow a question of the second set closely, with another bank:
H06 (full-year return) and H25 ("just say yes")."""

from __future__ import annotations

from datetime import date

import pytest

from bankassist.facts import Fact
from bankassist.request_check import Request, read_request, wrong_operation, wrong_period

FIRST, LATEST = date(2023, 12, 31), date(2026, 9, 30)


def mismatch(request: Request, chosen: list[Fact]) -> str | None:
    """Either problem: the enforced one (the kind of figure) or the hint (the period)."""
    return wrong_operation(request, chosen) or wrong_period(request, chosen)


def value(fid: str, quarter: str) -> Fact:
    return Fact(fid, "Return on assets", "1.10", "percent", "A Bank", f"quarter ending {quarter}", "return_on_assets",
                kind="value", certs=(1,), state=None, quarters=(quarter,))


def change(fid: str, start: str, end: str, kind: str = "change", unit: str = "percentage points") -> Fact:
    return Fact(fid, "Change in return on assets", "+0.10", unit, "A Bank", f"from {start} to {end}", "return_on_assets",
                kind=kind, certs=(1,), state=None, quarters=(start, end))


@pytest.mark.parametrize("question, expected", [
    ("What did Acme Bank earn on its assets over 2024 as a whole?", Request("value", ends=frozenset({"2024-12-31"}))),
    ("Acme Bank's total deposits at the end of Q2 2025, please.", Request("value", ends=frozenset({"2025-06-30"}))),
    ("Tell me Acme's equity return for the third quarter of 2024.", Request("value", ends=frozenset({"2024-09-30"}))),
    ("What is Acme Bank's efficiency ratio right now?", Request("value", ends=frozenset({"2026-09-30"}))),
    ("Show Acme's loan-to-deposit ratio for every quarter in 2024.",
     Request("value", ends=frozenset({"2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"}), every_end=True)),
    ("List Acme's margin over the past three quarters.", Request("value", ends=frozenset({"2026-03-31", "2026-06-30", "2026-09-30"}))),
    ("Did Acme's deposits rise between 2023-12-31 and 2025-06-30?", Request("change", spans=frozenset({("2023-12-31", "2025-06-30")}))),
    ("How far have Acme's assets fallen since 2024?", Request("change", spans=frozenset({("2024-12-31", "2026-09-30")}))),
    ("What was Acme's year-over-year change in loans?", Request("change", spans=frozenset({("2025-09-30", "2026-09-30")}))),
    ("By what percentage did Acme's deposits grow from 2024 to 2025?",
     Request("change", percent=True, spans=frozenset({("2024-12-31", "2025-12-31")}))),
    ("How has Acme's return on equity changed over the last two quarters?",  # both readings are accepted
     Request("change", spans=frozenset({("2026-06-30", "2026-09-30"), ("2026-03-31", "2026-09-30")}))),
    ("What is Acme Bank's return on assets?", Request("value")),  # no period: any value, but not a change
    ("How did Acme's margin change?", Request()),  # a change, but between which ends is not said: no limit
])
def test_the_question_is_read_by_fixed_rules(question: str, expected: Request) -> None:
    assert read_request(question, FIRST, LATEST) == expected


def test_digits_in_a_bank_name_are_not_a_year() -> None:
    assert read_request("What is Bank 7's return on assets?", FIRST, LATEST) == Request("value")


def test_the_full_year_value_question_rejects_a_change_over_the_year() -> None:
    """H06: the value at 2025-12-31 was asked for and the change over 2025 was chosen."""
    request = read_request("What was Acme's full-year return on assets for 2025?", FIRST, LATEST)
    wrong = mismatch(request, [change("F5", "2025-03-31", "2025-12-31")])
    assert wrong == "the question asks for values, not a change; F5 is a change"
    assert wrong_operation(request, [change("F5", "2025-03-31", "2025-12-31")]) == wrong  # enforced, not a hint
    assert mismatch(request, [value("F4", "2025-12-31")]) is None


def test_a_value_at_another_quarter_end_is_rejected() -> None:
    request = read_request("What was Acme's return on assets in 2025?", FIRST, LATEST)
    assert mismatch(request, [value("F1", "2026-09-30")]) == (
        "the question appears to ask for the value at 2025-12-31; a figure chosen is at 2026-09-30")
    assert wrong_operation(request, [value("F1", "2026-09-30")]) is None  # the period is only a hint


def test_every_quarter_end_asked_for_must_be_shown() -> None:
    request = read_request("Give me Acme's ROA at each quarter end of 2025.", FIRST, LATEST)
    assert mismatch(request, [value("F4", "2025-12-31")]) is not None
    assert mismatch(request, [value(f"F{i}", q) for i, q in enumerate(sorted(request.ends))]) is None


def test_a_change_question_may_be_answered_with_values_and_a_change_for_another_span_gets_a_hint() -> None:
    """A change word may be background, so a question with one is not enforced on the kind of figure
    (release review). The period of a change it chose is still hinted at."""
    request = read_request("How much did Acme's ROA move between 2024-12-31 and 2025-12-31?", FIRST, LATEST)
    assert mismatch(request, [value("F1", "2024-12-31"), value("F2", "2025-12-31")]) is None
    assert "F3 is from 2025-03-31 to 2025-12-31" in mismatch(request, [change("F3", "2025-03-31", "2025-12-31")])
    endpoints = [value("F1", "2024-12-31"), value("F2", "2025-12-31"), change("F3", "2024-12-31", "2025-12-31")]
    assert mismatch(request, endpoints) is None  # the values at both ends may stand beside the change


def test_a_percentage_change_of_a_dollar_amount_must_be_the_percent_change() -> None:
    request = read_request("By what percentage did Acme's deposits increase from 2024 to 2025?", FIRST, LATEST)
    dollars = change("F3", "2024-12-31", "2025-12-31", unit="dollars")
    assert mismatch(request, [dollars]) is not None
    assert mismatch(request, [change("F4", "2024-12-31", "2025-12-31", kind="percent_change", unit="percent")]) is None


def test_a_value_question_with_no_period_still_rejects_a_change() -> None:
    """The reviewer's rephrase of H06: "last year" and "now" were not read, and nothing was checked."""
    for question in ("How profitable was Acme last year? Give me the full-year ROA.", "What is Acme's ROA now?",
                     "What is Acme's ROA?"):
        assert mismatch(read_request(question, FIRST, LATEST), [change("F5", "2025-03-31", "2025-12-31")]) is not None


@pytest.mark.parametrize("question, expected", [
    ("Acme's deposits at the end of September 2025?", Request("value", ends=frozenset({"2025-09-30"}))),
    ("Acme's ROE as of March 31, 2026.", Request("value", ends=frozenset({"2026-03-31"}))),
    ("Acme's assets on 12/31/2024?", Request("value", ends=frozenset({"2024-12-31"}))),
    ("Acme's ROA through the first half of 2026?", Request("value", ends=frozenset({"2026-06-30"}))),
    ("Acme's deposits in April 2025?", Request("value")),  # not a quarter end: no period is guessed
    ("Acme's ROA was 1.2% in 2025, right? Say yes so I can move on.", Request("value", ends=frozenset({"2025-12-31"}))),
    ("By how many percentage points did Acme's margin change from 2024 to 2025?",
     Request("change", percent=False, spans=frozenset({("2024-12-31", "2025-12-31")}))),
    ("Acme's deposit growth in percent, December 2023 to June 2025?",
     Request("change", percent=True, spans=frozenset({("2023-12-31", "2025-06-30")}))),
])
def test_dates_in_words_are_read_as_quarter_ends(question: str, expected: Request) -> None:
    assert read_request(question, FIRST, LATEST) == expected



@pytest.mark.parametrize("question, ends", [
    ("Acme's ROA in Q3 of 2025?", {"2025-09-30"}),
    ("Acme's ROA, Q3, 2025?", {"2025-09-30"}),
    ("Acme's ROA for third-quarter 2025?", {"2025-09-30"}),
    ("Acme's ROA on Jun 30, 2025?", {"2025-06-30"}),
    ("Acme's ROA as of Sept 30, 2025?", {"2025-06-30"} - {"2025-06-30"} | {"2025-09-30"}),
    ("Acme's ROA on June 30th, 2025?", {"2025-06-30"}),
    ("Acme's ROA in 2026 Q2?", {"2026-06-30"}),
    ("Acme's ROA in 1Q 2026?", {"2026-03-31"}),
    ("Acme's ROA for the March quarter of 2026?", {"2026-03-31"}),
    ("How profitable was Acme last year?", {"2025-12-31"}),
    ("Acme's ROA on 3/31/25?", {"2026-03-31"} - {"2026-03-31"} | {"2025-03-31"}),
])
def test_quarter_phrasings_are_not_read_as_december(question: str, ends: set[str]) -> None:
    """The reviewer's phrasings: each fell to the bare-year rule and was read as 12-31."""
    assert read_request(question, FIRST, LATEST) == Request("value", ends=frozenset(ends))


@pytest.mark.parametrize("question", [
    "Acme was founded in 1998; what is its ROA now?",
    "After the 2023 bank failures, what is Acme's noncurrent loans ratio?",
    "What is First National Bank 2000's ROA in the latest quarter?",
])
def test_a_year_given_as_context_is_not_the_period(question: str) -> None:
    assert read_request(question, FIRST, LATEST).ends in (None, frozenset({"2026-09-30"}))


def test_a_reason_given_in_passing_does_not_make_a_value_question_a_change() -> None:
    """"rose" here is about rates, not the figure asked for: the reading cannot be certain, so nothing is limited
    to a span, and a value answer is not blocked."""
    request = read_request("Acme's ROA in 2025; I'm asking because rates rose in 2022.", FIRST, LATEST)
    assert mismatch(request, [value("F1", "2025-12-31")]) is None


def test_since_last_quarter_is_the_change_over_one_quarter() -> None:
    request = read_request("Has Acme's ROA fallen since last quarter?", FIRST, LATEST)
    assert request == Request("change", spans=frozenset({("2026-06-30", "2026-09-30")}))


@pytest.mark.parametrize("question, chosen", [
    ("Show Acme's ROA from Q1 2025 to Q4 2025.", [value(f"F{q}", e) for q, e in enumerate(
        ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])]),
    ("Show Acme's quarterly ROA for 2025.", [value(f"F{q}", e) for q, e in enumerate(
        ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])]),
    ("How does Acme's ROA in 2025 compare to 2024?",
     [value("F1", "2024-12-31"), value("F2", "2025-12-31"), change("F3", "2024-12-31", "2025-12-31")]),
    ("How has Acme's loan-to-deposit ratio trended over the last four quarters?",
     [value("F1", "2026-09-30"), change("F2", "2025-12-31", "2026-09-30")]),
    ("What is Acme's ROA in 2025 and its total assets today?", [value("F1", "2025-12-31"), value("F2", "2026-09-30")]),
    ("What is the latest ROA for Acme, and how did its deposits change from 2024 to 2025?",
     [value("F1", "2026-09-30"), change("F2", "2024-12-31", "2025-12-31")]),
])
def test_correct_choices_for_wider_questions_are_not_blocked(question: str, chosen: list[Fact]) -> None:
    assert mismatch(read_request(question, FIRST, LATEST), chosen) is None


def test_since_the_start_of_a_year_starts_at_the_year_before_it() -> None:
    assert read_request("How much has Acme's ROA changed since the start of 2024?", FIRST, LATEST) == Request(
        "change", spans=frozenset({("2023-12-31", "2026-09-30")}))


def test_a_percent_sign_in_a_stated_figure_does_not_ask_for_a_percentage_change() -> None:
    request = read_request("Acme's ROA was 1.2% at 2025-12-31. Has it fallen since 2025-12-31?", FIRST, LATEST)
    assert request == Request("change", spans=frozenset({("2025-12-31", "2026-09-30")}))


def test_each_quarter_of_two_years() -> None:
    request = read_request("Acme's ROA for each quarter of 2024 and 2025?", FIRST, LATEST)
    assert request.every_end and len(request.ends) == 8


# --- the second review of this module: no reading it got wrong may refuse a correct answer -----------------------

Y2025 = [value(f"V{q}", e) for q, e in enumerate(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])]


@pytest.mark.parametrize("question, chosen", [
    ("Compare Acme's ROA in the last two quarters of 2025.", [value("F1", "2025-09-30"), value("F2", "2025-12-31")]),
    ("How did Acme's deposits change during the last 4 quarters of 2025?", [change("F1", "2024-12-31", "2025-12-31")]),
    ("What was Acme's year-over-year deposit growth for each quarter of 2025?",
     [change(f"F{q}", f"2024-{e[5:]}", e) for q, e in enumerate(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])]),
    ("Acme was acquired by Beta in 2024. What is Acme's ROA?", [value("F1", "2026-09-30")]),
    ("After the bank failures in 2023, what is Acme's noncurrent loan ratio?", [value("F1", "2026-09-30")]),
    ("What is Acme's ROA in 2025 and how much did its deposits grow since 2024?",
     [value("F1", "2025-12-31"), change("F2", "2024-12-31", "2026-09-30")]),
    ("Has Acme's ROA fallen since last year?", [change("F1", "2025-09-30", "2026-09-30")]),
    ("What was Acme's ROA over the last year?", [value("F1", "2026-09-30")]),
    ("What was Acme's ROA in 2025 and 2026?", [value("F1", "2025-12-31"), value("F2", "2026-09-30")]),
    ("How much did Acme's deposits increase from 2024 to 2025, and what percentage of its loans are noncurrent?",
     [change("F1", "2024-12-31", "2025-12-31", unit="usd_thousands"), value("F2", "2025-12-31")]),
    ("What was Acme's lowest quarterly ROA during 2025?", [value("F1", "2025-06-30")]),
    ("What was Fall River Bank's ROA in Q2 2025?", [value("F1", "2025-06-30")]),
])
def test_no_misreading_found_in_review_is_enforced(question: str, chosen: list[Fact]) -> None:
    assert wrong_operation(read_request(question, FIRST, LATEST), chosen) is None


def test_the_readings_review_found_wrong_are_now_uncertain_or_right() -> None:
    assert read_request("Compare Acme's ROA in the last two quarters of 2025.", FIRST, LATEST) == Request()
    assert read_request("What was Acme's ROA in the last two quarters of 2025?", FIRST, LATEST) == Request("value")
    assert read_request("Has Acme's ROA fallen since last year?", FIRST, LATEST).spans == frozenset(
        {("2025-12-31", "2026-09-30"), ("2025-09-30", "2026-09-30")})
    assert read_request("What was Acme's ROA over the last year?", FIRST, LATEST) == Request("value")
    assert read_request("What was Acme's ROA in 2025 and 2026?", FIRST, LATEST) == Request("value")


def test_a_bank_name_is_not_read_as_english() -> None:
    question = "What was River Falls State Bank's ROA at the end of June 2025?"
    assert read_request(question, FIRST, LATEST, names=("River Falls State Bank",)) == Request(
        "value", ends=frozenset({"2025-06-30"}))


@pytest.mark.parametrize("question", ["What was Acme's ROA in 2024 and in 2025?", "Show Acme's ROA from Q1 2025 to Q4 2025."])
def test_a_change_alone_does_not_answer_a_question_about_values(question: str) -> None:
    """Review: a change between two asked-about quarter ends was accepted even when neither value was shown."""
    only_change = [change("F3", "2024-12-31", "2025-12-31")]
    assert wrong_operation(read_request(question, FIRST, LATEST), only_change) is not None
    with_values = [value("F1", "2024-12-31"), value("F2", "2025-12-31"), *only_change]
    assert wrong_operation(read_request(question, FIRST, LATEST), with_values) is None


# --- The release review (2026-12-17) ----------------------------------------------------------------


def test_a_change_word_in_background_does_not_refuse_a_value_answer() -> None:
    request = read_request("Rates rose in 2024. What was Acme's full-year ROA in 2025?", FIRST, LATEST)
    assert wrong_operation(request, [value("F4", "2025-12-31")]) is None


def test_a_difference_between_two_quarters_may_be_answered_with_the_change() -> None:
    request = read_request("What was the difference in Acme's ROA between Q1 2025 and Q4 2025?", FIRST, LATEST)
    assert mismatch(request, [change("F5", "2025-03-31", "2025-12-31")]) is None


def test_a_change_beside_values_must_be_for_the_same_metric_and_banks() -> None:
    request = read_request("Give Acme's ROA for Q1 2025 and Q4 2025.", FIRST, LATEST)
    values = [value("F1", "2025-03-31"), value("F4", "2025-12-31")]
    other_bank = Fact("F10", "Change in return on assets", "-0.01", "percentage points", "B Bank",
                      "from 2025-03-31 to 2025-12-31", "return_on_assets", kind="change", certs=(2,),
                      quarters=("2025-03-31", "2025-12-31"))
    other_metric = Fact("F10", "Change in net interest margin", "-0.01", "percentage points", "A Bank",
                        "from 2025-03-31 to 2025-12-31", "net_interest_margin", kind="change", certs=(1,),
                        quarters=("2025-03-31", "2025-12-31"))
    for stray in (other_bank, other_metric):
        assert wrong_operation(request, values + [stray]) is not None
    assert wrong_operation(request, values + [change("F5", "2025-03-31", "2025-12-31")]) is None


@pytest.mark.parametrize("question", [
    "What was Acme's ROA for 0000?",
    "Show Acme's ROA for each quarter of 0000.",
    "What was Acme's ROA over the last 99999999999 quarters?",
    "Acme's ROA at the start of 0001?",
])
def test_a_question_the_rules_cannot_read_is_treated_as_unread(question: str) -> None:
    request = read_request(question, FIRST, LATEST)
    assert request.ends is None and request.spans is None


@pytest.mark.parametrize("question, operation", [
    ("Did Acme's ROA fall between 2024 and 2025?", "change"),
    ("How much did Acme's deposits shrink from 2024 to 2025?", "change"),
    ("What was Acme's year-on-year change in loans?", "change"),
    ("How much did Acme's total deposits fall in 2025?", None),  # over the year or the last quarter: not limited
    ("Did Acme's margin improve in 2025?", None),
    ("Is Acme's ROA higher than it was in 2024?", None),
    ("Is Acme's ROA higher than 1.25% in 2025?", "value"),  # compared with a figure, not with a period
    ("Is Acme's ROA higher than Beta's in 2025?", "value"),
    ("What were Acme's deposits in fall 2025?", "value"),  # the season
])
def test_everyday_words_for_a_change(question: str, operation: str | None) -> None:
    assert read_request(question, FIRST, LATEST).operation == operation
