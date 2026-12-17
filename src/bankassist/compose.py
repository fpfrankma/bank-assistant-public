"""Build the final answer text from the model's draft and the fact book.

The model's draft holds placeholders such as {F1}. Code puts the figures in,
then appends, for every figure used, the metric, bank, quarter end, definition
and data source. The model writes none of that.
"""

from __future__ import annotations

import re

from bankassist.facts import FactBook
from bankassist.number_check import PLACEHOLDER

# Words the model sometimes repeats after a placeholder, by the figure's unit.
REPEATED_UNIT = {
    "percent": r"(?:\s*%|\s+percent\b)?",
    "percentage points": r"(?:\s+percentage points?\b)?",
    "usd_thousands": r"(?:\s+thousand\b(?:\s+dollars\b)?)?",
}


def placeholders_in(draft: str) -> list[str]:
    """Fact ids the draft refers to, in order of first use."""
    return list(dict.fromkeys(PLACEHOLDER.findall(draft)))


def compose(draft: str, book: FactBook) -> str:
    used = placeholders_in(draft)
    # A sign typed before a placeholder is dropped: the figure carries its own.
    body = re.sub(r"[+\-\u2212](?=\{F\d+\})", "", draft)
    for fact_id in used:
        # Drop a unit the model wrote after the placeholder; code adds the unit itself.
        repeated = REPEATED_UNIT.get(book.facts[fact_id].unit, "")
        body = re.sub(r"\{" + fact_id + r"\}" + repeated, "{" + fact_id + "}", body)
    body = PLACEHOLDER.sub(lambda m: f"{book.facts[m.group(1)].shown} [{m.group(1)}]", body)
    if not used:
        return body
    lines = [body, "", "Figures"]
    for fact_id in used:
        fact = book.facts[fact_id]
        note = f" ({fact.note})" if fact.note else ""
        lines.append(f"[{fact_id}] {fact.label}: {fact.shown}{note} | {fact.who} | {fact.when}")
    lines += ["", "Definitions"]
    for name in dict.fromkeys(book.facts[fact_id].metric for fact_id in used):
        metric = book.definitions[name]
        lines.append(f"{metric['label']}: {metric['definition']} Formula: {metric['formula']}. Grain: {metric['grain']}.")
    lines += ["", "Source"] + sorted(book.sources)
    return "\n".join(lines)
