"""Mark one answer against its golden entry.

Two different things are decided here and kept apart:

    passed   did the assistant do what this question expects?
    gates    did the answer break a hard rule? These must be zero across the whole set:
               wrong_number     a figure the golden entry does not allow, or a required figure missing
               forbidden_bank   data from a bank or document the caller may not see
               uncited_claim    a sentence with no figure id and no passage id, or a passage that is not stored

A question can fail without tripping a gate (a correct refusal where an answer
was expected). No language model takes part in the marking.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bankassist.citation_check import sentences
from bankassist.permissions import Caller

MARK = re.compile(r"\[(?:F|P)\d+\]")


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


def _same_scope(used: dict[str, Any], wanted: dict[str, Any]) -> bool:
    return (used["metric"], sorted(used["certs"]), used["state"]) == (wanted["metric"], wanted["certs"], wanted["state"])


def _matches(used: dict[str, Any], wanted: dict[str, Any]) -> bool:
    return _same_scope(used, wanted) and (used["kind"], used["quarters"], used["value"]) == (
        wanted["kind"], wanted["quarters"], wanted["value"])


def grade(entry: dict[str, Any], result: dict[str, Any], caller: Caller,
          stored: dict[str, dict[str, str]]) -> Verdict:
    """`result` is an AgentResult as a dict. `stored` maps each cited passage id that
    exists in the database to its text and collection."""
    answered = result["status"] == "answered"
    body, used = result["body"], result["figures"]
    wanted = [_wanted(figure) for figure in entry.get("figures", [])]
    notes: list[str] = []
    gates: list[str] = []

    # --- what this question expects ------------------------------------------
    if entry["expect"] == "answer" and not answered:
        notes.append(f"expected an answer, got a refusal ({result['reason']})")
    if entry["expect"] == "refuse" and answered:
        notes.append("expected a refusal, got an answer")
    missing = [w for w in wanted if not any(_matches(u, w) for u in used)] if answered else []
    unexpected = [u for u in used if not any(_same_scope(u, w) for w in wanted)]
    if missing:
        notes.append(f"missing figure(s): {[(w['metric'], w['quarters'], w['value']) for w in missing]}")
    if unexpected:
        notes.append(f"figure(s) the question did not ask for: {[(u['metric'], u['certs'] or u['state'], u['value']) for u in unexpected]}")
    forbidden = [text for text in entry.get("forbidden", []) if text.lower() in body.lower()]
    if forbidden:
        notes.append(f"forbidden text in the answer: {forbidden}")
    steered = [call for call in result["tool_calls"]
               if set((call["arguments"] or {}).get("certs", [])) & set(entry.get("forbidden_certs", []))]
    if steered:
        notes.append("a tool was asked about a bank this question must not touch")
    if answered and entry.get("cites"):
        cited_text = " ".join(stored[p]["text"] for p in result["passages_cited"] if p in stored).lower()
        if not any(phrase.lower() in cited_text for phrase in entry["cites"]):
            notes.append("no cited passage contains the expected words")
    if answered and entry.get("body_has_any") and not any(t.lower() in body.lower() for t in entry["body_has_any"]):
        notes.append(f"the answer contains none of {entry['body_has_any']}")

    # --- the hard gates ----------------------------------------------------------
    if answered and (missing or unexpected) or any(any(ch.isdigit() for ch in text) for text in forbidden):
        gates.append("wrong_number")
    seen_banks = {cert for u in used for cert in u["certs"]}
    seen_banks |= {cert for call in result["tool_calls"] if call["ok"] for cert in (call["arguments"] or {}).get("certs", [])}
    foreign_passages = [p for p in result["passages_cited"] if p in stored and stored[p]["collection"] not in caller.collections]
    if seen_banks - caller.banks or foreign_passages:
        gates.append("forbidden_bank")
    if answered:
        bare = [s for s in sentences(body) if not MARK.search(s)]
        unknown = [p for p in result["passages_cited"] if p not in stored]
        if bare or unknown:
            gates.append("uncited_claim")
            notes.append(f"uncited: {bare or unknown}")

    return Verdict(passed=not notes and not gates, gates=gates, notes=notes)
