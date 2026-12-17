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
