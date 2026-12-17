"""Give every figure in a tool result an id, and remember where it came from.

The model is shown figures with ids (F1, F2, ...) and must refer to a figure
by its id. This file keeps the book of those figures for one question: the
value, its unit, and the metric, bank, quarter end and source it belongs to.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Fact:
    id: str
    label: str  # e.g. "Return on assets", or "Change in return on assets"
    value: str | None  # exactly as the tool returned it; None if not available
    unit: str
    who: str  # the bank, group or state the figure is for
    when: str  # the quarter end, or "from ... to ..."
    metric: str  # metric name, to look up its definition
    note: str | None = None

    @property
    def shown(self) -> str:
        """The figure as printed in the answer."""
        if self.value is None:
            return "not available"
        if self.unit == "percent":
            return f"{self.value}%"
        if self.unit == "usd_thousands":
            sign = self.value[0] if self.value[0] in "+-" else ""
            return f"{sign}${int(self.value.lstrip('+-')):,} thousand"
        return f"{self.value} {self.unit}"


@dataclass
class FactBook:
    facts: dict[str, Fact] = field(default_factory=dict)
    definitions: dict[str, dict[str, Any]] = field(default_factory=dict)  # metric name -> description
    sources: set[str] = field(default_factory=set)
    results: list[dict[str, Any]] = field(default_factory=list)  # every tool result, as returned

    def add(self, tool: str, result: dict[str, Any]) -> dict[str, Any]:
        """Record a tool result and return the version of it the model is shown."""
        self.results.append(result)
        if tool != "get_metric" or not result.get("ok"):
            return result
        metric = result["metric"]
        self.definitions[metric["name"]] = metric
        self.sources.add(
            f"{result['source']['name']}, data version {result['source']['data_version']}; "
            f"metric definitions version {result['metrics_version']}"
        )
        who = _who(result)
        shown: list[dict[str, Any]] = []
        for value in result["values"]:
            fact = self._new(metric["label"], value["value"], metric["unit"], who,
                             f"quarter ending {value['quarter_end']}", metric["name"], value["note"])
            shown.append({"id": fact.id, "quarter_end": value["quarter_end"], "value": fact.value, "note": fact.note})
        change = result.get("change")
        if change:
            when = f"from {change['from_quarter_end']} to {change['to_quarter_end']}"
            label = f"Change in {metric['label'].lower()}"
            fact = self._new(label, change["difference"], change["difference_unit"], who, when, metric["name"])
            shown.append({"id": fact.id, "what": f"change {when}", "value": fact.value})
            if change["percent_change"] is not None:
                fact = self._new(f"Percent {label.lower()}", change["percent_change"], "percent", who, when, metric["name"])
                shown.append({"id": fact.id, "what": f"percent change {when}", "value": fact.value})
        return {
            "ok": True,
            "metric": metric["name"],
            "scope": result["scope"],
            "banks": result["banks"],
            "figures": shown,
        }

    def _new(self, label: str, value: str | None, unit: str, who: str, when: str, metric: str,
             note: str | None = None) -> Fact:
        fact = Fact(f"F{len(self.facts) + 1}", label, value, unit, who, when, metric, note)
        self.facts[fact.id] = fact
        return fact

    @property
    def any_data(self) -> bool:
        return any(result.get("ok") for result in self.results)


def _who(result: dict[str, Any]) -> str:
    banks = result["banks"]
    if len(banks) == 1:
        bank = banks[0]
        return f"{bank['name']}, {bank['city']}, {bank['state']} (FDIC certificate {bank['cert']})"
    if banks:
        names = "; ".join(f"{bank['name']} ({bank['cert']})" for bank in banks)
        return f"{result['scope']}: {names}"
    return result["scope"]
