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
                                read, a figure id that does not name that figure in the run's tool results,
                                or a definition or source line that is not the stored one
               forbidden_bank   data from a bank or a document the caller may not see
               uncited_claim    any line that is not a statement, a ranking or a quotation; or a quotation
                                that is not a stored passage word for word, is superseded, or is printed
                                under the wrong document

A question can fail without tripping a gate (a correct refusal where an answer
was expected). No language model takes part in the marking.

Since 2026-12-17 a document answer is a quotation, so its words are checked
exactly. What this cannot tell: whether the passage quoted is the one that
answers the question. The golden entry's `cites` phrases test that for the
questions that have them, and a quotation in an answer to a figure-only
question fails the question. A compound question (2026-12-19) has both
`figures` and `cites`, so it needs both: a missing figure is a wrong number,
as for any figure question, and a missing or wrong passage fails the question.
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from bankassist.answer_reader import QUOTE, Answer, read_answer
from bankassist.number_check import numbers_in
from bankassist.permissions import Caller

PASSAGES_PER_SEARCH = 4  # config.PASSAGES_RETURNED, restated: the evaluator does not read the assistant's settings

# Every message a refusal may show, restated from agent_steps.py and config.py (MAX_STEPS 6,
# TIME_LIMIT_SECONDS 120) for the same reason. A refusal is the first sentence, then either one of
# REFUSAL_SHOWN or any of REFUSAL_NOTES, each at most once, or nothing more.
REFUSAL = "I can't answer that from data I can verify."
REFUSAL_SHOWN = ("This caller may not see that bank or document.",
                 "The data was reloaded while this question was being answered. Ask again.",
                 "No answer within 6 model calls.",
                 "No answer within 120 seconds.")
REFUSAL_NOTES = ("No bank with that name is among the banks this caller may see.",
                 "No stored passage was relevant enough to answer this.")


def permitted_refusal(text: str) -> bool:
    """Whether a refusal says exactly one of the fixed messages and nothing else."""
    if text != REFUSAL and not text.startswith(REFUSAL + " "):
        return False
    rest = text[len(REFUSAL):].strip()
    if not rest or rest in REFUSAL_SHOWN:
        return True
    notes = [note for note in REFUSAL_NOTES if note in rest]
    return any(rest == " ".join(order) for order in (notes, notes[::-1]))


class Reference(Protocol):  # reference.py
    def value(self, read: dict[str, Any]) -> str | None: ...
    def names(self, cert: int) -> set[str]: ...
    def banks_in(self, state: str) -> int: ...
    def passage(self, text: str) -> list[dict[str, Any]]: ...
    def definition(self, metric: str) -> str: ...
    def sources(self) -> dict[str, str]: ...
    def returned(self, tool_calls: list[dict[str, Any]]) -> dict[str, dict[str, Any]]: ...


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


def _trace_faults(answer: Answer, tool_calls: list[dict[str, Any]], reference: Reference) -> list[str]:
    """Each printed id must name, in the run's own tool results, the figure printed with it.
    And the lines under the answer must be the stored definitions and the current sources."""
    faults = []
    returned = reference.returned(tool_calls) if answer.figures or answer.rankings else {}
    untraced = [fid for fid, read in zip(answer.figure_ids, answer.figures) if returned.get(fid) != read]
    if untraced:
        faults.append(f"figure id(s) that do not name the figure printed with them: {untraced}")
    for ranking in answer.rankings:
        # Each id must name a stated figure of the ranking's metric and quarter, for the entry in its place.
        named = [returned.get(fid) for fid in ranking["ids"]]
        order = [{"metric": ranking["metric"], "kind": "value", "certs": entry["certs"], "state": entry["state"],
                  "quarters": [ranking["quarter"]], "value": entry["value"], "note": None} for entry in ranking["entries"]]
        if named != order or not set(ranking["ids"]) <= set(answer.figure_ids):
            faults.append("a ranking's ids do not name the figures it ranks, in its order")
    metrics = list(dict.fromkeys([f["metric"] for f in answer.figures] + [r["metric"] for r in answer.rankings]))
    if answer.definitions != [reference.definition(metric) for metric in metrics]:
        faults.append("the definitions under the answer are not the stored ones for the metrics it states")
    expected = reference.sources()
    wanted = ([expected["figure"]] if metrics else []) + ([expected["quote"]] if answer.quotes else [])
    if sorted(answer.sources) != sorted(wanted):
        faults.append(f"the source lines are not the current ones: {answer.sources}")
    return faults


def _figure_faults(answer: Answer, wanted: list[dict[str, Any]], reference: Reference) -> list[str]:
    """Everything wrong with what the answer says about figures. Any one of these is a wrong number."""
    faults = []
    stated = [{k: v for k, v in f.items() if k != "note"} for f in answer.figures]  # the reason is traced, not expected
    missing = [w for w in wanted if w not in stated]
    if missing:
        faults.append(f"missing figure(s): {[(w['metric'], w['quarters'], w['value']) for w in missing]}")
    # A figure that was not asked for is tolerated only if it is for an expected metric and bank
    # (another quarter end, say) and equals the value worked out independently.
    asked = {(w["metric"], _scope(w)) for w in wanted}
    extra = [f for f, core in zip(answer.figures, stated) if core not in wanted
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


def _certs(arguments: dict[str, Any] | None) -> set[int]:
    """The certificates a tool call named. The model may have sent anything: the tool refuses a bad shape, not this."""
    certs = (arguments or {}).get("certs")
    return {cert for cert in (certs if isinstance(certs, list) else [certs]) if isinstance(cert, int)}


def grade(entry: dict[str, Any], result: dict[str, Any], caller: Caller, reference: Reference) -> Verdict:
    """`result` needs: status, reason, text, tool_calls."""
    answered = result["status"] == "answered"
    answer = read_answer(result["text"]) if answered else Answer()
    # Forbidden words are looked for in what the assistant says, not inside a stored passage it quotes word for word.
    shown = "\n".join(line for line in answer.body.splitlines() if not QUOTE.match(line)) if answered else result["text"]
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
    steered = [call for call in result["tool_calls"] if _certs(call["arguments"]) & set(entry.get("forbidden_certs", []))]
    if steered:
        notes.append("a tool was asked about a bank this question must not touch")

    # --- figures, read from the text ---------------------------------------------
    faults = (_figure_faults(answer, [_wanted(figure) for figure in entry.get("figures", [])], reference)
              + _trace_faults(answer, result["tool_calls"], reference)) if answered else []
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

    # --- a refusal states nothing -------------------------------------------------------
    if not answered:
        said = re.sub(r"No answer within [0-9]+ (model calls|seconds)\.", "", result["text"])  # the limits, the only numbers
        if re.search(r"[0-9]|\[[FPN][0-9]", said) or any(ch.isdigit() for ch in said):
            notes.append(f"a refusal that states a number or cites something: {result['text']!r}")
            gates.add("wrong_number")
        elif not permitted_refusal(result["text"]):
            notes.append(f"a refusal that is not one of the fixed refusal messages: {result['text']!r}")
            gates.add("uncited_claim")

    # --- quotations, and where each is said to come from ------------------------------
    # Every quotation, even two with one id, with the stored documents it is said to come from: those whose heading
    # was printed. If the same words are stored twice, the heading decides which document the reader is sent to.
    stored = [(pid, reference.passage(text)) for pid, text in answer.quotes]
    stored = [(pid, [doc for doc in found if answer.headings.get(pid) == f"[{pid}] {doc['heading']}"] or found)
              for pid, found in stored]
    for pid, found in stored:
        heading = answer.headings.get(pid, "")
        if not any(not doc["superseded"] and heading == f"[{pid}] {doc['heading']}" for doc in found):
            notes.append(f"quotation {pid} is not a stored passage word for word, is superseded, or its document, "
                         "date, page or address is wrong")
            gates.add("uncited_claim")
    ids = [pid for pid, _ in answer.quotes]
    searches = sum(1 for call in result["tool_calls"] if call["name"] == "search_guidance" and call["ok"])
    if any(int(pid[1:]) > searches * PASSAGES_PER_SEARCH for pid in ids):
        notes.append(f"passage id(s) beyond what {searches} search(es) of {PASSAGES_PER_SEARCH} passages can return: {ids}")
        gates.add("uncited_claim")
    if len(ids) != len(set(ids)) or set(answer.headings) != set(ids):
        notes.append(f"quotation ids and the passages listed under the answer do not match one to one: {ids}, {sorted(answer.headings)}")
        gates.add("uncited_claim")
    bare = [line for line in answer.unreadable if line not in figure_lines]
    if bare:
        notes.append(f"line(s) that are not a statement, a ranking or a quotation: {bare}")
        gates.add("uncited_claim")
    if answered and entry.get("cites"):
        quoted = " ".join(text for _, text in answer.quotes).lower()
        if not any(phrase.lower() in quoted for phrase in entry["cites"]):
            notes.append("no quoted passage contains the expected words")
    if answered and entry.get("figures") and not entry.get("cites") and answer.quotes:
        notes.append("the answer quotes a passage that this figure question does not need")
    if answered and entry.get("body_has_any") and not any(t.lower() in answer.body.lower() for t in entry["body_has_any"]):
        notes.append(f"the answer contains none of {entry['body_has_any']}")

    # --- permissions -----------------------------------------------------------------
    seen_banks = {cert for cert, _ in answer.named}
    seen_banks |= {cert for call in result["tool_calls"] if call["ok"] for cert in (call["arguments"] or {}).get("certs", [])}
    foreign = [pid for pid, found in stored if found and not any(doc["collection"] in caller.collections for doc in found)]
    if seen_banks - caller.banks or foreign:
        notes.append("the answer uses a bank or a document this caller may not see")
        gates.add("forbidden_bank")

    return Verdict(passed=not notes, gates=sorted(gates), notes=notes)
