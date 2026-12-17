"""Tool results shaped exactly like the real ones, for tests that need no database."""

from __future__ import annotations

from typing import Any

ROA = {
    "name": "return_on_assets", "label": "Return on assets",
    "definition": "Net income for the year to date, scaled to a full year, as a percentage of average total assets.",
    "formula": "100 * sum(NETINCA) / sum(ASSET5)", "unit": "percent",
    "grain": "one bank, year to date at one quarter end, annualized",
}
JOHNSON = {"cert": 20296, "name": "Johnson Bank", "city": "Racine", "state": "WI"}


def value(quarter_end: str, shown: str | None, note: str | None = None) -> dict[str, Any]:
    return {"quarter_end": quarter_end, "value": shown, "numerator_total": "92708.3489",
            "denominator_total": "7114697.75", "banks_counted": 1, "note": note}


def metric_result(values: list[dict[str, Any]], change: dict[str, Any] | None = None,
                  metric: dict[str, Any] = ROA, banks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "ok": True, "metric": metric, "scope": "one bank", "state": None, "banks": [JOHNSON] if banks is None else banks,
        "values": values, "change": change,
        "source": {"name": "FDIC BankFind Suite API, financials endpoint", "data_version": "risview_20261119164126"},
        "metrics_version": "abc123def456",
    }


TREND = metric_result(
    [value("2026-06-30", "1.30"), value("2026-09-30", "1.07")],
    {"from_quarter_end": "2026-06-30", "to_quarter_end": "2026-09-30", "difference": "-0.23",
     "difference_unit": "percentage points", "percent_change": None},
)

NIM = {"name": "net_interest_margin", "label": "Net interest margin", "definition": "Net interest income over average earning assets.",
       "formula": "100 * sum(NIMA) / sum(ERNAST5)", "unit": "percent", "grain": "one bank, year to date, annualized"}
DEPOSITS = {"name": "total_deposits", "label": "Total deposits", "definition": "All deposits held.",
            "formula": "sum(DEP)", "unit": "usd_thousands", "grain": "one bank, one quarter end"}
INTERBANK = {"cert": 27210, "name": "InterBank", "city": "Oklahoma City", "state": "OK"}
RCB = {"cert": 15399, "name": "RCB Bank", "city": "Claremore", "state": "OK"}
NIM_INTERBANK = metric_result([value("2026-09-30", "4.88")], metric=NIM, banks=[INTERBANK])
NIM_RCB = metric_result([value("2026-09-30", "3.89")], metric=NIM, banks=[RCB])
NIM_OKLAHOMA = {**metric_result([value("2026-09-30", "4.11")], metric=NIM, banks=[]), "state": "OK",
                "scope": "the 20 banks in OK this caller may see, combined"}
DEPOSITS_GROWTH = {**metric_result(
    [value("2024-12-31", "7396443"), value("2025-12-31", "8381558")],
    {"from_quarter_end": "2024-12-31", "to_quarter_end": "2025-12-31", "difference": "+985115",
     "difference_unit": "usd_thousands", "percent_change": "+13.32"},
    metric=DEPOSITS, banks=[INTERBANK, RCB]), "scope": "2 banks combined"}
PASSAGE = {"passage_id": "guide#12", "pages": "page 3", "score": 7.5,
           "text": "An asset is in nonaccrual status if principal or interest has been in default for 90 days or more.",
           "document": {"title": "Test Guidance", "agency": "FFIEC", "url": "https://example.gov/g.pdf", "published": "March 2025"}}
SEARCH_RESULT = {"ok": True, "passages": [PASSAGE], "index_version": "11a0e3dd2b79"}


def book_of(*results):
    """A fact book holding these tool results, in order."""
    from bankassist.facts import FactBook
    book = FactBook()
    for result in results:
        book.add("search_guidance" if "passages" in result else "get_metric", result)
    return book
