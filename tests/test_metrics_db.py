"""The ten metrics against the loaded database, through the read-only role.

Stage 2's finish line is the first test: every metric, for five banks, equals
a value in tests/hand_checked.yaml, computed from the raw API responses by a
separate script without this project's metrics code.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from bankassist.fetch import quarter_ends
from bankassist.metric_query import MetricRequest, run
from bankassist.metrics import load_metrics

pytestmark = pytest.mark.db
METRICS = load_metrics()
SHEET = yaml.safe_load((Path(__file__).parent / "hand_checked.yaml").read_text(encoding="utf-8"))
QUARTER: date = SHEET["quarter"]
FIVE = tuple(SHEET["banks"])
SHEET_DATA_VERSION = "risview_20261119164126"


def one(reader, metric: str, **who):
    return run(reader, METRICS, MetricRequest(metric, (QUARTER,), **who))[0]


def as_decimal(text: str | None) -> Decimal | None:
    return None if text is None else Decimal(text)


def test_the_sheet_was_worked_out_from_the_data_version_that_is_loaded(reader) -> None:
    loaded = reader.execute("SELECT index_name FROM load_state WHERE endpoint = 'financials'").fetchone()[0]
    assert loaded == SHEET_DATA_VERSION, "the FDIC data changed: redo tests/hand_checked.yaml"


@pytest.mark.parametrize("cert", FIVE)
def test_all_ten_metrics_match_the_hand_checked_values(reader, cert: int) -> None:
    for name in METRICS.metrics:
        result = one(reader, name, certs=(cert,))
        assert result.banks == 1
        assert result.value == as_decimal(SHEET["banks"][cert][name]["expected"]), (cert, name)


def test_a_group_is_total_over_total_and_agrees_with_the_apis_own_sums(reader) -> None:
    for name, metric in METRICS.metrics.items():
        result = one(reader, name, certs=FIVE)
        line = SHEET["group"][name]
        assert result.banks == 5
        assert result.value == Decimal(line["expected"]), name
        api_totals = [Decimal(part) for part in line["api_sum"].split(" / ")]
        ours = [result.numerator] if metric.denominator is None else [result.numerator, result.denominator]
        for mine, theirs in zip(ours, api_totals):
            assert abs(mine - theirs) <= 5, name  # the API drops each bank's fraction


def test_a_group_ratio_is_not_the_average_of_the_banks_ratios(reader) -> None:
    group = one(reader, "return_on_equity", certs=FIVE)
    each = [one(reader, "return_on_equity", certs=(cert,)).value for cert in FIVE]
    assert group.value == Decimal("17.39")
    assert sum(each) / 5 == Decimal("-30.226")  # dragged down by one bank at -206.51


def test_computed_ratios_match_the_ratios_the_fdic_published(reader) -> None:
    """Five banks, twelve quarters, seven ratios. The two explained differences:
    the FDIC publishes ROE rounded to 2 decimals, and it publishes 0 where a
    bank has no loans and the ratio is not defined."""
    quarters = tuple(quarter_ends(QUARTER, 12))
    compared = undefined = 0
    for name, metric in METRICS.metrics.items():
        if metric.fdic_published is None:
            continue
        column = metric.fdic_published.lower()
        for cert in FIVE:
            published = dict(
                reader.execute(f"SELECT repdte, {column} FROM financials WHERE cert = %s", (cert,)).fetchall()
            )
            for result in run(reader, METRICS, MetricRequest(name, quarters, certs=(cert,))):
                if result.denominator == 0:
                    assert result.value is None and published[result.quarter] == 0
                    undefined += 1
                    continue
                exact = 100 * result.numerator / result.denominator
                tolerance = Decimal("0.005") if name == "return_on_equity" else Decimal("1e-9")
                assert abs(exact - published[result.quarter]) <= tolerance, (name, cert, result.quarter)
                compared += 1
    assert (compared, undefined) == (396, 24)  # 5 x 12 x 7 = 420


def test_a_state_total_covers_every_loaded_bank_in_the_state(reader) -> None:
    result = one(reader, "total_assets", state="WI")
    banks, total = reader.execute(
        "SELECT count(*), sum(f.asset) FROM financials f JOIN institutions i USING (cert)"
        " WHERE i.stalp = 'WI' AND f.repdte = %s", (QUARTER,),
    ).fetchone()
    assert (result.banks, result.value) == (banks, total)
    assert result.banks == 150


def test_a_trend_comes_back_oldest_first_one_value_per_quarter(reader) -> None:
    quarters = tuple(quarter_ends(QUARTER, 4))
    results = run(reader, METRICS, MetricRequest("loan_to_deposit_ratio", quarters, certs=(20296,)))
    assert [r.quarter for r in results] == sorted(quarters)
    assert all(r.value is not None and r.banks == 1 for r in results)


def test_a_quarter_or_bank_that_is_not_loaded_gives_no_value(reader) -> None:
    old = run(reader, METRICS, MetricRequest("total_assets", (date(2019, 12, 31),), certs=(20296,)))[0]
    assert (old.value, old.banks, old.note) == (None, 0, "1 of 1 banks have no report for this quarter")
    unknown = one(reader, "total_assets", certs=(999_999_999,))
    assert (unknown.value, unknown.banks) == (None, 0)


def test_a_group_with_a_bank_that_has_no_report_gives_no_total(reader) -> None:
    """Without this a bank missing a quarter would drop out of a combined total, and the total would be too small."""
    group = one(reader, "total_assets", certs=(20296, 999_999_999))
    assert (group.value, group.banks, group.note) == (None, 1, "1 of 2 banks have no report for this quarter")
