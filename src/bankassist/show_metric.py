"""Print one metric from the command line, for checking values by hand.

Examples:
    python -m bankassist.show_metric return_on_assets --cert 20296 --quarters 4
    python -m bankassist.show_metric loan_to_deposit_ratio --state WI
"""

from __future__ import annotations

import argparse

import psycopg

from bankassist import config
from bankassist.fetch import quarter_ends
from bankassist.metric_query import InvalidRequest, MetricRequest, run
from bankassist.metrics import load_metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Show one metric for banks or a state.")
    parser.add_argument("metric")
    parser.add_argument("--cert", type=int, action="append", default=[], help="repeat for a group")
    parser.add_argument("--state")
    parser.add_argument("--quarters", type=int, default=1, help="how many quarter ends, newest back")
    args = parser.parse_args()

    metric_set = load_metrics()
    with psycopg.connect(config.READER_DSN) as conn:  # the read-only role is enough
        latest = conn.execute("SELECT max(repdte) FROM financials").fetchone()[0]
        request = MetricRequest(
            metric=args.metric,
            quarters=tuple(quarter_ends(latest, args.quarters)),
            certs=tuple(args.cert),
            state=args.state,
        )
        try:
            values = run(conn, metric_set, request)
        except InvalidRequest as problem:
            raise SystemExit(f"Refused: {problem}")

    metric = metric_set.metrics[args.metric]
    print(f"{metric.label} = {metric.formula_text}   [{metric.unit}; metrics version {metric_set.version}]")
    for v in values:
        shown = v.note if v.value is None else v.value
        totals = f"{v.numerator}" if v.denominator is None else f"{v.numerator} / {v.denominator}"
        print(f"  {v.quarter}  {shown}   (totals: {totals}; banks: {v.banks})")


if __name__ == "__main__":
    main()
