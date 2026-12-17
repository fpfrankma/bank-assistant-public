"""Read a finished answer from its text alone, for the evaluator.

The evaluator does not ask the assistant which figures it used. It reads the
answer the way a person would, line by line, and every line must be one of:

    a statement    <Metric> for <who>, quarter ending <date>: <value> [F1].
                   Change in <metric> for <who>, from <date> to <date>: up|down <amount> [F2].
    a ranking      <Metric>, quarter ending <date>, from highest to lowest: <who> at <value>; ... [F1] [F2].
    a claim        any sentence that ends with passage ids, such as [P1]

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
    rf"(?:quarter ending (?P<quarter>{DATE})|from (?P<start>{DATE}) to (?P<end>{DATE})): (?P<reading>.+) \[F\d+\]\.$")
RANKING = re.compile(
    rf"^(?P<label>[A-Za-z][A-Za-z \-]*?), quarter ending (?P<quarter>{DATE}), from highest to lowest: "
    rf"(?P<entries>.+?)(?: \[F\d+\])+\.$")
AMOUNT = re.compile(r"^(?P<sign>-?)(?:(?P<percent>\d+(?:\.\d+)?)%|\$(?P<dollars>\d{1,3}(?:,\d{3})*) thousand|(?P<points>\d+(?:\.\d+)?) percentage points)$")
# The two reasons a figure can be missing, and nothing after them.
NOT_AVAILABLE = re.compile(r"not available \((not defined: [a-z ,\-]+ is zero|\d+ of \d+ banks have a missing input)\)")
PASSAGE_ID = re.compile(r"\[(P\d+)\]")
FOOTER_HEADINGS = ("Passages", "Definitions", "Source")
CHANGE_PREFIXES = (("Percent change in ", "percent_change"), ("Change in ", "change"))


@dataclass
class Answer:
    figures: list[dict[str, Any]] = field(default_factory=list)  # metric, kind, certs, state, quarters, value
    named: list[tuple[int, str]] = field(default_factory=list)  # each (certificate, the bank name printed with it)
    counted: list[tuple[str, int]] = field(default_factory=list)  # each (state, how many banks the answer says it covers)
    rankings: list[dict[str, Any]] = field(default_factory=list)  # metric, quarter, entries: [(certs, state, value)]
    claims: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    passages: dict[str, str] = field(default_factory=dict)  # P1 -> the passage text printed under the answer
    headings: dict[str, str] = field(default_factory=dict)  # P1 -> the line above it: title, agency, date, pages, address
    body: str = ""


def read_answer(text: str) -> Answer:
    lines = text.splitlines()
    cut = next((i for i, line in enumerate(lines) if line in FOOTER_HEADINGS and (i == 0 or not lines[i - 1].strip())), len(lines))
    answer = Answer(body="\n".join(line for line in lines[:cut] if line.strip()))
    for i, line in enumerate(lines[cut:], start=cut):  # under "Passages": "[P1] title | ..." then the quoted text
        match = re.match(r"^\[(P\d+)\] ", line)
        if match and i + 1 < len(lines) and lines[i + 1].startswith('    "') and lines[i + 1].endswith('"'):
            answer.passages[match.group(1)] = lines[i + 1][5:-1]
            answer.headings[match.group(1)] = line
    for line in answer.body.splitlines():
        figure, ranking = _statement(line), _ranking(line)
        if figure or ranking:
            who = [figure.pop("who")] if figure else [entry.pop("who") for entry in ranking["entries"]]
            answer.named += [pair for scope in who for pair in scope["named"]]
            answer.counted += [scope["counted"] for scope in who if scope["counted"]]
            (answer.figures if figure else answer.rankings).append(figure or ranking)
        elif PASSAGE_ID.search(line) and "[F" not in line and "{" not in line:
            answer.claims.append(line)
        else:
            answer.unreadable.append(line)
    return answer


def _scope(who: str) -> dict[str, Any] | None:
    """Who a figure is for: banks by certificate, or the caller's banks in one state. Never both."""
    named = [(int(cert), name) for name, cert in re.findall(r"(?:^|, | and )(.+?) \(FDIC certificate (\d+)\)", who)]
    state = re.fullmatch(r"the (\d+) banks in ([A-Z]{2}) this caller may see, combined", who)
    if bool(named) == bool(state):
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
        value = ("-" if moved.group(1) == "down" else "+") + size
    quarters = [match.group("quarter")] if kind == "value" else [match.group("start"), match.group("end")]
    return {"metric": metric, "kind": kind, **scope, "quarters": quarters, "value": value}


def _ranking(line: str) -> dict[str, Any] | None:
    match = RANKING.match(line)
    metric = LABELS.get(match.group("label").lower()) if match else None
    if metric is None:
        return None
    entries = []
    for entry in match.group("entries").split("; "):
        who, _, amount = entry.rpartition(" at ")
        scope, value = _scope(who), _amount(amount, _unit(metric, "value"))
        if scope is None or value is None:
            return None
        entries.append({**scope, "value": value})
    return {"metric": metric, "quarter": match.group("quarter"), "entries": entries}
