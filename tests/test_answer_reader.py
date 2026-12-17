"""The evaluator's reader against the application's writer. No database, no model."""

from __future__ import annotations

from sample_results import DEPOSITS_GROWTH, NIM_INTERBANK, NIM_OKLAHOMA, NIM_RCB, SEARCH_RESULT, TREND, book_of, metric_result, value

from bankassist.answer_reader import read_answer
from bankassist.compose import compose
from bankassist.draft import Reading, read_draft
from bankassist.independent import LABELS
from bankassist.metrics import load_metrics


def test_every_statement_the_application_writes_is_read_back_exactly() -> None:
    missing = metric_result([value("2026-09-30", None, "not defined: average total loans and leases is zero")])
    loss = metric_result([value("2026-09-30", "-0.52")])
    book = book_of(TREND, NIM_INTERBANK, NIM_RCB, NIM_OKLAHOMA, DEPOSITS_GROWTH, missing, loss)
    answer = read_answer(compose(Reading(figure_ids=list(book.facts)), book))
    assert answer.unreadable == [] and len(answer.rankings) == 1
    written = [{"metric": f.metric, "kind": f.kind, "certs": sorted(f.certs), "state": f.state, "quarters": list(f.quarters), "value": f.value}
               for f in book.facts.values()]
    assert answer.figures == written


def test_names_certificates_and_bank_counts_are_read_from_the_text() -> None:
    book = book_of(NIM_INTERBANK, NIM_OKLAHOMA, DEPOSITS_GROWTH)
    answer = read_answer(compose(Reading(figure_ids=["F1", "F2", "F3"]), book))
    assert set(answer.named) == {(27210, "InterBank, Oklahoma City, OK"), (27210, "InterBank"), (15399, "RCB Bank")}
    assert set(answer.counted) == {("OK", 20)}  # read from the statement and again from the ranking line


def test_the_ranking_is_read_in_the_order_printed() -> None:
    book = book_of(NIM_RCB, NIM_INTERBANK)
    ranking = read_answer(compose(Reading(figure_ids=["F1", "F2"]), book)).rankings[0]
    assert [(entry["certs"], entry["value"]) for entry in ranking["entries"]] == [([27210], "4.88"), ([15399], "3.89")]


def test_a_quotation_and_where_it_is_said_to_come_from_are_read() -> None:
    book = book_of(SEARCH_RESULT)
    answer = read_answer(compose(read_draft("A loan is nonaccrual after {N1} days in default [P1].", book), book))
    assert answer.quotes == [("P1", SEARCH_RESULT["passages"][0]["text"])]
    assert answer.headings["P1"].startswith("[P1] Test Guidance | FFIEC")
    assert answer.sources == ["Document passage index version 11a0e3dd2b79"] and answer.unreadable == []


def test_the_ids_definitions_and_sources_are_read() -> None:
    book = book_of(NIM_RCB, NIM_INTERBANK)
    answer = read_answer(compose(Reading(figure_ids=["F1", "F2"]), book))
    assert answer.figure_ids == ["F1", "F2"] and answer.rankings[0]["ids"] == ["F2", "F1"]
    assert answer.definitions == ["Net interest margin: Net interest income over average earning assets. Formula: 100 * sum(NIMA) / sum(ERNAST5). "
                                  "Grain: one bank, year to date, annualized."]
    assert answer.sources == ["FDIC BankFind Suite API, financials endpoint, data version risview_20261119164126; metric definitions version abc123def456"]


def test_lines_outside_the_grammar_are_unreadable() -> None:
    for line in ["InterBank had a net interest margin of 4.88% [F1].",
                 "Net interest margin for InterBank (FDIC certificate 27210), quarter ending 2026-09-30: $4.88 thousand [F1].",
                 "Change in net interest margin for InterBank (FDIC certificate 27210), from 2025-09-30 to 2026-09-30: up 0.23% [F3].",
                 "Net interest margin for InterBank (FDIC certificate 27210), quarter ending 2026-09-30: 4.88%, which is 20% above its peers [F1].",
                 "Net charge-off rate for InterBank (FDIC certificate 27210), quarter ending 2026-09-30: not available (not defined: average total loans and leases is zero), which is 20% above its peers [F1].",
                 "Change in total deposits for InterBank (FDIC certificate 27210), from 2024-12-31 to 2025-12-31: no change ($985,115 thousand) [F3].",
                 "Change in total deposits for InterBank (FDIC certificate 27210), from 2024-12-31 to 2025-12-31: up $0 thousand [F3].",
                 "RCB Bank had the higher net interest margin [P1].",
                 '"An asset is in nonaccrual status." [P1] and so RCB Bank had the higher margin.',
                 "Gross margin for InterBank (FDIC certificate 27210), quarter ending 2026-09-30: 4.88% [F1].",
                 "So RCB Bank had the higher net interest margin."]:
        assert read_answer(line).unreadable == [line], line


def test_the_evaluators_metric_labels_match_the_labels_the_application_prints() -> None:
    assert LABELS == {metric.label.lower(): name for name, metric in load_metrics().metrics.items()}
