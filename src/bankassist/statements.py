"""Write the sentences about figures. Code writes them; the model does not.

The model only chooses which figures answer the question, by id. Each chosen
figure becomes one statement in a fixed form, built from the tool result:

    Return on assets for Johnson Bank, Racine, WI (FDIC certificate 20296), quarter ending 2026-09-30: 1.30% [F1].
    Change in total deposits for RCB Bank, Claremore, OK (FDIC certificate 15399), from 2024-12-31 to 2025-12-31: up $127,622 thousand [F6].

"up" and "down" come from the sign of the change. When two or more chosen
figures are the same metric at the same quarter end, code also says which is
higher:

    Net interest margin, quarter ending 2026-09-30, from highest to lowest: InterBank, ... at 4.88%; RCB Bank, ... at 3.89% [F1] [F2].

So a sentence about a figure cannot name the wrong bank, metric or quarter,
cannot reverse a comparison, and cannot contain a number of the model's own.
"""

from __future__ import annotations

from decimal import Decimal

from bankassist.facts import Fact


def statement(fact: Fact) -> str:
    return f"{fact.label} for {fact.who}, {fact.when}: {_reading(fact)} [{fact.id}]."


def _reading(fact: Fact) -> str:
    if fact.value is None:
        return f"not available ({fact.note})" if fact.note else "not available"
    if fact.kind == "value":
        return ("-" if fact.value.startswith("-") else "") + fact.amount  # a loss or a net recovery is negative
    change = Decimal(fact.value)
    if change == 0:
        return f"no change ({fact.amount})"
    return f"{'up' if change > 0 else 'down'} {fact.amount}"


def rankings(facts: list[Fact]) -> list[str]:
    """One sentence for each metric and quarter end that two or more of the chosen figures share."""
    groups: dict[tuple[str, str], list[Fact]] = {}
    for fact in facts:
        if fact.kind == "value" and fact.value is not None:
            groups.setdefault((fact.metric, fact.when), []).append(fact)
    lines = []
    for (_, when), group in groups.items():
        if len({fact.who for fact in group}) < 2 or len({Decimal(fact.value) for fact in group}) < 2:
            continue  # one bank, or all the same as printed: then there is no order to state
        ordered = sorted(group, key=lambda fact: Decimal(fact.value), reverse=True)  # equal values keep their order
        entries = "; ".join(f"{fact.who} at {_reading(fact)}" for fact in ordered)
        ids = " ".join(f"[{fact.id}]" for fact in ordered)
        lines.append(f"{group[0].label}, {when}, from highest to lowest: {entries} {ids}.")
    return lines
