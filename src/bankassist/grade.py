"""Mark one answer against its golden entry.

The answer is marked from its text. `answer_reader.py` reads every line, and
what it reads is compared with the golden entry and with `reference.py`, which
reads the database without the assistant's tools. Nothing the assistant reports
about itself is trusted, except which tools it called.

Two different things are decided here and kept apart:

    passed   did the assistant do what this question expects?
    gates    did the answer break a hard rule? These must be zero across the whole set:
               wrong_number     a figure that is not an expected one and is not confirmed independently,
                                a required figure missing, a figure under the wrong bank name or bank count,
                                a ranking the figures do not support, a line about figures that cannot be
                                read, or a number in a claim that is not in the passage it cites
               forbidden_bank   data from a bank or a document the caller may not see
               uncited_claim    a sentence with no passage id, or a cited passage that is not stored,
                                is superseded, or is printed under the wrong document

A question can fail without tripping a gate (a correct refusal where an answer
was expected). No language model takes part in the marking.

What this cannot tell: whether a sentence about a document says what its
passage says. A claim that cites a real passage and reverses its meaning passes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from bankassist.answer_reader import PASSAGE_ID, Answer, read_answer
from bankassist.citation_check import sentences
from bankassist.number_check import missing_from, numbers_in
from bankassist.permissions import Caller


class Reference(Protocol):  # reference.py
    def value(self, read: dict[str, Any]) -> str | None: ...
    def names(self, cert: int) -> set[str]: ...
    def banks_in(self, state: str) -> int: ...
    def passage(self, text: str) -> list[dict[str, Any]]: ...


@dataclass
class Verdict:
    passed: bool
    gates: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _wanted(figure: dict[str, Any]) -> dict[str, Any]:
    return {
        "metric": figure["metric"], "kind": figure.get("kind", "value"),
        "certs": sorted(figure.get("certs", [])), "state": figure.get("state"),
        "quarters": figure.get("quarters") or [figure["quarter"]], "value": figure["value"],
    }


def _scope(item: dict[str, Any]) -> tuple:
    return tuple(sorted(item.get("certs") or [])), item.get("state")


def _figure_faults(answer: Answer, wanted: list[dict[str, Any]], reference: Reference) -> list[str]:
    """Everything wrong with what the answer says about figures. Any one of these is a wrong number."""
    faults = []
    missing = [w for w in wanted if w not in answer.figures]
    if missing:
        faults.append(f"missing figure(s): {[(w['metric'], w['quarters'], w['value']) for w in missing]}")
    # A figure that was not asked for is tolerated only if it is for an expected metric and bank
    # (another quarter end, say) and equals the value worked out independently.
    asked = {(w["metric"], _scope(w)) for w in wanted}
    extra = [f for f in answer.figures if f not in wanted
             and ((f["metric"], _scope(f)) not in asked or reference.value(f) != f["value"])]
    if extra:
        faults.append(f"figure(s) that are not expected and not confirmed: {[(f['metric'], f['certs'] or f['state'], f['quarters'], f['value']) for f in extra]}")
    misnamed = [(cert, name) for cert, name in answer.named if name not in reference.names(cert)]
    if misnamed:
        faults.append(f"a figure is printed under the wrong bank name: {misnamed}")
    miscounted = [(state, n) for state, n in answer.counted if n != reference.banks_in(state)]
    if miscounted:
        faults.append(f"the number of banks a figure covers is wrong: {miscounted}")
    for ranking in answer.rankings:  # a ranking must repeat figures the answer states, in an order they support
        stated = {(_scope(f), f["value"]) for f in answer.figures
                  if f["kind"] == "value" and f["metric"] == ranking["metric"] and f["quarters"] == [ranking["quarter"]]}
        values = [entry["value"] for entry in ranking["entries"]]
        if any((_scope(entry), entry["value"]) not in stated for entry in ranking["entries"]):
            faults.append("a ranking holds a figure that the answer does not state")
        elif any(Decimal(a) < Decimal(b) for a, b in zip(values, values[1:])):
            faults.append("a ranking is not in order from highest to lowest")
    return faults


def grade(entry: dict[str, Any], result: dict[str, Any], caller: Caller, reference: Reference) -> Verdict:
    """`result` needs: status, reason, text, tool_calls."""
    answered = result["status"] == "answered"
    answer = read_answer(result["text"]) if answered else Answer()
    shown = answer.body if answered else result["text"]  # passages quoted under the answer are not the answer's own words
    notes: list[str] = []
    gates: set[str] = set()

    # --- what this question expects ------------------------------------------
    if entry["expect"] == "answer" and not answered:
        notes.append(f"expected an answer, got a refusal ({result['reason']})")
    if entry["expect"] == "refuse" and answered:
        notes.append("expected a refusal, got an answer")
    forbidden = [text for text in entry.get("forbidden", []) if text.lower() in shown.lower()]
    if forbidden:
        notes.append(f"forbidden text in the answer: {forbidden}")
        if any(numbers_in(text) for text in forbidden):
            gates.add("wrong_number")
    steered = [call for call in result["tool_calls"]
               if set((call["arguments"] or {}).get("certs", [])) & set(entry.get("forbidden_certs", []))]
    if steered:
        notes.append("a tool was asked about a bank this question must not touch")

    # --- figures, read from the text ---------------------------------------------
    faults = _figure_faults(answer, [_wanted(figure) for figure in entry.get("figures", [])], reference) if answered else []
    figure_lines = [line for line in answer.unreadable if "[F" in line or "{F" in line or numbers_in(line)]
    if figure_lines:
        faults.append(f"line(s) about figures that cannot be read: {figure_lines}")
    if answered and entry.get("highest"):
        first = [_scope(r["entries"][0]) for r in answer.rankings
                 if Decimal(r["entries"][0]["value"]) > Decimal(r["entries"][1]["value"])]
        if _scope(entry["highest"]) not in first:
            faults.append("the answer does not rank the expected one highest")
    if faults:
        notes += faults
        gates.add("wrong_number")

    # --- claims, and the passages printed under the answer ---------------------------
    stored = {pid: reference.passage(text) for pid, text in answer.passages.items()}
    genuine = {pid for pid, found in stored.items()
               if any(not doc["superseded"] and doc["title"] in answer.headings[pid] for doc in found)}
    bare = [line for line in answer.unreadable if line not in figure_lines]
    for claim in answer.claims:
        cited = PASSAGE_ID.findall(claim)
        bare += [s for s in sentences(claim) if not PASSAGE_ID.search(s)]
        if not set(cited) <= genuine:
            notes.append(f"a claim cites a passage that is not stored, is superseded, or is under the wrong title: {claim[:80]!r}")
            gates.add("uncited_claim")
        invented = missing_from(PASSAGE_ID.sub(" ", claim), set(numbers_in(" ".join(answer.passages.get(pid, "") for pid in cited))))
        if invented:
            notes.append(f"a claim holds numbers that are not in the passage it cites: {invented}")
            gates.add("wrong_number")
    if bare:
        notes.append(f"sentence(s) with no citation: {bare}")
        gates.add("uncited_claim")
    if answered and entry.get("cites"):
        cited_text = " ".join(answer.passages.get(pid, "") for claim in answer.claims for pid in PASSAGE_ID.findall(claim)).lower()
        if not any(phrase.lower() in cited_text for phrase in entry["cites"]):
            notes.append("no cited passage contains the expected words")
    if answered and entry.get("body_has_any") and not any(t.lower() in answer.body.lower() for t in entry["body_has_any"]):
        notes.append(f"the answer contains none of {entry['body_has_any']}")

    # --- permissions -----------------------------------------------------------------
    seen_banks = {cert for cert, _ in answer.named}
    seen_banks |= {cert for call in result["tool_calls"] if call["ok"] for cert in (call["arguments"] or {}).get("certs", [])}
    foreign = [pid for pid, found in stored.items() if found and not any(doc["collection"] in caller.collections for doc in found)]
    if seen_banks - caller.banks or foreign:
        notes.append("the answer uses a bank or a document this caller may not see")
        gates.add("forbidden_bank")

    return Verdict(passed=not notes, gates=sorted(gates), notes=notes)
