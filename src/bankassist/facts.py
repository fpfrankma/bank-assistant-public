"""Give every figure and every passage in a tool result an id, and remember where it came from.

The model is shown figures with ids (F1, F2, ...) and passages with ids
(P1, P2, ...), and must refer to them by id. This file keeps the book for one
question: each figure's value, unit, metric, bank, quarter end and source, and
each passage's text, document, pages and address.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bankassist.number_check import NUMBER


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
    kind: str = "value"  # "value", "change" or "percent_change"
    certs: tuple[int, ...] = ()  # the banks it covers; empty for a state figure
    state: str | None = None
    quarters: tuple[str, ...] = ()  # one quarter end for a value; (from, to) for a change
    source: str = ""  # the data and definitions versions it was computed from

    @property
    def amount(self) -> str:
        """The figure's size with its unit and no sign: "1.30%", "$7,194,646 thousand", "3.64 percentage points"."""
        digits = self.value.lstrip("+-")
        if self.unit == "percent":
            return f"{digits}%"
        if self.unit == "usd_thousands":
            return f"${int(digits):,} thousand"
        return f"{digits} {self.unit}"


@dataclass
class FactBook:
    facts: dict[str, Fact] = field(default_factory=dict)
    definitions: dict[str, dict[str, Any]] = field(default_factory=dict)  # metric name -> description
    passage_sources: dict[str, str] = field(default_factory=dict)  # P1 -> the passage index version it came from
    results: list[dict[str, Any]] = field(default_factory=list)  # every tool result, as returned
    passages: dict[str, dict[str, Any]] = field(default_factory=dict)  # P1 -> passage, as returned
    numbers: dict[str, tuple[str, str]] = field(default_factory=dict)  # N1 -> (passage id, the number as printed)

    def add(self, tool: str, result: dict[str, Any]) -> dict[str, Any]:
        """Record a tool result and return the version of it the model is shown."""
        self.results.append(result)
        if tool == "search_guidance" and result.get("ok"):
            return self._add_passages(result)
        if tool != "get_metric" or not result.get("ok"):
            return result
        metric = result["metric"]
        self.definitions[metric["name"]] = metric
        source = (f"{result['source']['name']}, data version {result['source']['data_version']}; "
                  f"metric definitions version {result['metrics_version']}")
        who = _who(result)
        scope = {"certs": tuple(bank["cert"] for bank in result["banks"]), "state": result.get("state"), "source": source}
        shown: list[dict[str, Any]] = []
        for value in result["values"]:
            fact = self._new(metric["label"], value["value"], metric["unit"], who,
                             f"quarter ending {value['quarter_end']}", metric["name"], value["note"],
                             quarters=(value["quarter_end"],), **scope)
            shown.append({"id": fact.id, "quarter_end": value["quarter_end"], "value": fact.value, "note": fact.note})
        change = result.get("change")
        if change:
            when = f"from {change['from_quarter_end']} to {change['to_quarter_end']}"
            span = {"quarters": (change["from_quarter_end"], change["to_quarter_end"]), **scope}
            label = f"Change in {metric['label'].lower()}"
            fact = self._new(label, change["difference"], change["difference_unit"], who, when, metric["name"],
                             kind="change", **span)
            shown.append({"id": fact.id, "what": f"change {when}", "value": fact.value})
            if change["percent_change"] is not None:
                fact = self._new(f"Percent {label.lower()}", change["percent_change"], "percent", who, when,
                                 metric["name"], kind="percent_change", **span)
                shown.append({"id": fact.id, "what": f"percent change {when}", "value": fact.value})
        return {
            "ok": True,
            "metric": metric["name"],
            "scope": result["scope"],
            "banks": result["banks"],
            "figures": shown,
        }

    def _add_passages(self, result: dict[str, Any]) -> dict[str, Any]:
        """Give each passage an id (P1, P2, ...), and each number inside it an id (N1, N2, ...).

        The model is shown the passage with every number replaced by its id, so
        it has no digits to copy. To repeat a number it writes the id, and code
        puts the number back."""
        shown = []
        for passage in result["passages"]:
            known = {p["passage_id"]: pid for pid, p in self.passages.items()}
            pid = known.get(passage["passage_id"]) or f"P{len(self.passages) + 1}"
            self.passages[pid] = passage
            self.passage_sources[pid] = f"Document passage index version {result['index_version']}"
            shown.append({"id": pid, "document": self._mask(passage["document"]["title"], pid),
                          "text": self._mask(passage["text"], pid)})
        view: dict[str, Any] = {"ok": True, "passages": shown}
        if not shown:
            view["note"] = result.get("note", "no passage found")
        return view

    def _mask(self, text: str, pid: str) -> str:
        def number_id(match: re.Match) -> str:
            for nid, owner in self.numbers.items():  # the same number in the same passage keeps one id
                if owner == (pid, match.group(0)):
                    return "{" + nid + "}"
            nid = f"N{len(self.numbers) + 1}"
            self.numbers[nid] = (pid, match.group(0))
            return "{" + nid + "}"

        return NUMBER.sub(number_id, text)

    def _new(self, label: str, value: str | None, unit: str, who: str, when: str, metric: str,
             note: str | None = None, **details: Any) -> Fact:
        fact = Fact(f"F{len(self.facts) + 1}", label, value, unit, who, when, metric, note, **details)
        self.facts[fact.id] = fact
        return fact

    @property
    def any_data(self) -> bool:
        return any(result.get("ok") for result in self.results)


def _who(result: dict[str, Any]) -> str:
    """Who a figure is for, in words that can stand in a sentence. Every bank is named with its certificate number."""
    banks = result["banks"]
    if len(banks) == 1:
        bank = banks[0]
        return f"{bank['name']}, {bank['city']}, {bank['state']} (FDIC certificate {bank['cert']})"
    if banks:
        names = [f"{bank['name']} (FDIC certificate {bank['cert']})" for bank in banks]
        return ", ".join(names[:-1]) + f" and {names[-1]} combined"
    return result["scope"]  # a state: "the 150 banks in WI this caller may see, combined"
