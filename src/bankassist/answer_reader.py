"""Read a finished answer from its text alone, for the evaluator.

The evaluator does not ask the assistant which figures it used. It reads the
answer the way a person would, line by line, and every line must be one of:

    a statement    <Metric> for <who>, quarter ending <date>: <value> [F1].
                   Change in <metric> for <who>, from <date> to <date>: up|down <amount> [F2].
    a ranking      <Metric>, quarter ending <date>, from highest to lowest: <who> at <value>; ... [F1] [F2].
    a quotation    "<a stored passage, word for word>" [P1]

Anything else is returned as unreadable, and the evaluator counts it against
the answer. A statement whose unit does not suit its metric (a ratio in
dollars, a change in a ratio given in percent) is unreadable too.

This file is written separately from statements.py, which writes the lines,
and it takes the metric labels from independent.py, not from metrics.yaml.
A test checks that the writer and this reader agree.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bankassist.independent import AMOUNTS, LABELS

DATE = r"\d{4}-\d{2}-\d{2}"
STATEMENT = re.compile(
    rf"^(?P<label>[A-Za-z][A-Za-z \-]*?) for (?P<who>.+), "
    rf"(?:quarter ending (?P<quarter>{DATE})|from (?P<start>{DATE}) to (?P<end>{DATE})): (?P<reading>.+) \[(?P<id>F\d+)\]\.$")
RANKING = re.compile(
    rf"^(?P<label>[A-Za-z][A-Za-z \-]*?), quarter ending (?P<quarter>{DATE}), from highest to lowest: "
    rf"(?P<entries>.+?)(?P<ids>(?: \[F\d+\])+)\.$")
QUOTE = re.compile(r'^"(?P<text>.+)" \[(?P<id>P\d+)\]$')
AMOUNT = re.compile(r"^(?P<sign>-?)(?:(?P<percent>\d+(?:\.\d+)?)%|\$(?P<dollars>\d{1,3}(?:,\d{3})*) thousand|(?P<points>\d+(?:\.\d+)?) percentage points)$")
# The two reasons a figure can be missing, and nothing after them.
NOT_AVAILABLE = re.compile(r"not available \((not defined: [a-z ,\-]+ is zero|\d+ of \d+ banks have a missing input|\d+ of \d+ banks have no report for this quarter)\)")
PASSAGE_ID = re.compile(r"\[(P\d+)\]")
FOOTER_HEADINGS = ("Passages", "Definitions", "Source")
CHANGE_PREFIXES = (("Percent change in ", "percent_change"), ("Change in ", "change"))


@dataclass
class Answer:
    figures: list[dict[str, Any]] = field(default_factory=list)  # metric, kind, certs, state, quarters, value
    figure_ids: list[str] = field(default_factory=list)  # the id printed on each figure, in the same order
    named: list[tuple[int, str]] = field(default_factory=list)  # each (certificate, the bank name printed with it)
    counted: list[tuple[str, int]] = field(default_factory=list)  # each (state, how many banks the answer says it covers)
    rankings: list[dict[str, Any]] = field(default_factory=list)  # metric, quarter, entries, ids
    quotes: list[tuple[str, str]] = field(default_factory=list)  # each (P1, the quoted text)
    unreadable: list[str] = field(default_factory=list)
    headings: dict[str, str] = field(default_factory=dict)  # P1 -> the line under "Passages": title, agency, date, pages, address
    definitions: list[str] = field(default_factory=list)  # the lines under "Definitions"
    sources: list[str] = field(default_factory=list)  # the lines under "Source"
    body: str = ""

    @property
    def passages(self) -> dict[str, str]:
        return dict(self.quotes)


def read_answer(text: str) -> Answer:
    lines = text.splitlines()
    cut = next((i for i, line in enumerate(lines) if line in FOOTER_HEADINGS and (i == 0 or not lines[i - 1].strip())), len(lines))
    answer = Answer(body="\n".join(line for line in lines[:cut] if line.strip()))
    section = None
    for line in lines[cut:]:
        if line in FOOTER_HEADINGS:
            section = line
        elif line.strip() and section == "Passages":
            match = re.match(r"^\[(P\d+)\] ", line)
            if match:
                answer.headings[match.group(1)] = line
            else:
                answer.unreadable.append(line)
        elif line.strip():
            (answer.definitions if section == "Definitions" else answer.sources).append(line)
    for line in answer.body.splitlines():
        figure, ranking, quoted = _statement(line), _ranking(line), QUOTE.match(line)
        if figure or ranking:
            who = [figure.pop("who")] if figure else [entry.pop("who") for entry in ranking["entries"]]
            answer.named += [pair for scope in who for pair in scope["named"]]
            answer.counted += [scope["counted"] for scope in who if scope["counted"]]
            if figure:
                answer.figure_ids.append(figure.pop("id"))
                answer.figures.append(figure)
            else:
                answer.rankings.append(ranking)
        elif quoted:
            answer.quotes.append((quoted.group("id"), quoted.group("text")))
        else:
            answer.unreadable.append(line)
    return answer


def _scope(who: str) -> dict[str, Any] | None:
    """Who a figure is for: banks by certificate, or the caller's banks in one state. Never both."""
    named = [(int(cert), name) for name, cert in re.findall(r"(?:^|, | and )(.+?) \(FDIC certificate (\d+)\)", who)]
    state = re.fullmatch(r"the (\d+) banks in ([A-Z]{2}) this caller may see, combined", who)
    if bool(named) == bool(state):
        return None
    if named:  # the words must be exactly the banks, nothing before, between or after them
        parts = [f"{name} (FDIC certificate {cert})" for cert, name in named]
        if who != (parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f" and {parts[-1]} combined"):
            return None
    return {"certs": sorted(cert for cert, _ in named), "state": state.group(2) if state else None,
            "who": {"named": named, "counted": (state.group(2), int(state.group(1))) if state else None}}


def _amount(text: str, unit: str) -> str | None:
    """"1.30%" -> "1.30", "$7,194,646 thousand" -> "7194646", "-0.52%" -> "-0.52". None if it is not in `unit`."""
    match = AMOUNT.match(text)
    if not match or not match.group(unit):
        return None
    return match.group("sign") + match.group(unit).replace(",", "")


def _unit(metric: str, kind: str) -> str:
    if kind == "percent_change":
        return "percent"
    if metric in AMOUNTS:
        return "dollars"
    return "percent" if kind == "value" else "points"


def _statement(line: str) -> dict[str, Any] | None:
    match = STATEMENT.match(line)
    if not match:
        return None
    label, kind = match.group("label"), "value"
    for prefix, name in CHANGE_PREFIXES:
        if label.startswith(prefix):
            label, kind = label[len(prefix):], name
            break
    scope = _scope(match.group("who"))
    metric = LABELS.get(label.lower())
    if scope is None or metric is None or (kind == "value") != bool(match.group("quarter")):
        return None
    reading, unit = match.group("reading"), _unit(metric, kind)
    if kind == "value":
        value = _amount(reading, unit)
        if value is None and not NOT_AVAILABLE.fullmatch(reading):
            return None
    else:
        moved = re.fullmatch(r"(up|down) (.+)|no change \((.+)\)", reading)
        size = _amount(moved.group(2) or moved.group(3), unit) if moved else None
        if size is None or size.startswith("-"):
            return None
        if (moved.group(3) is not None) != (not any(digit in "123456789" for digit in size)):
            return None  # "no change" must be zero, and "up" or "down" must not be
        value = ("-" if moved.group(1) == "down" else "+") + size
    quarters = [match.group("quarter")] if kind == "value" else [match.group("start"), match.group("end")]
    return {"metric": metric, "kind": kind, **scope, "quarters": quarters, "value": value, "id": match.group("id")}


def _ranking(line: str) -> dict[str, Any] | None:
    match = RANKING.match(line)
    metric = LABELS.get(match.group("label").lower()) if match else None
    if metric is None:
        return None
    entries, ids = [], re.findall(r"F\d+", match.group("ids"))
    if len(match.group("entries").split("; ")) != len(ids) or len(ids) < 2:
        return None  # a ranking ranks at least two figures, one id for each
    for entry in match.group("entries").split("; "):
        who, _, amount = entry.rpartition(" at ")
        scope, value = _scope(who), _amount(amount, _unit(metric, "value"))
        if scope is None or value is None:
            return None
        entries.append({**scope, "value": value})
    return {"metric": metric, "quarter": match.group("quarter"), "entries": entries, "ids": ids}
