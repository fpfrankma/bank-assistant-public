"""The number post-check. Two questions, asked of every answer:

    1. Did the model type a figure itself?        (typed_numbers, on the draft)
    2. Is every number in the final text one that
       a tool returned?                           (unverified_numbers, on the final answer)

A "number" is a run of digits, with optional thousands commas and decimals,
that does not directly follow a letter or underscore. So "1.30", "7,194,646"
and the "1" in "1st" are numbers; the digits in "F1", "ASSET5" and "Q3" are
not. A date written YYYY-MM-DD counts as one number.
"""

from __future__ import annotations

import re
from typing import Any

NUMBER = re.compile(r"\d{4}-\d{2}-\d{2}|(?<![A-Za-z_\d])\d+(?:,\d{3})*(?:\.\d+)?")
PLACEHOLDER = re.compile(r"\{(F\d+)\}")


def numbers_in(text: str) -> list[str]:
    return [match.replace(",", "") for match in NUMBER.findall(text)]


def numbers_in_results(results: Any) -> set[str]:
    """Every number that appears anywhere in the tool results, in any text or numeric value."""
    if isinstance(results, dict):
        return set().union(*(numbers_in_results(value) for value in results.values()))
    if isinstance(results, list):
        return set().union(*(numbers_in_results(value) for value in results))
    if isinstance(results, bool) or results is None:
        return set()
    return set(numbers_in(str(results)))


def loose_numbers(results: list[dict[str, Any]]) -> set[str]:
    """Numbers the model may type itself because they are not figures:
    quarter-end dates and their years, certificate numbers, how many banks and
    how many quarters a result covers, and digits inside bank or city names.
    All are taken from the tool results."""
    allowed: set[str] = set()
    for result in results:
        for bank in result.get("banks", []) + result.get("matches", []):
            allowed.add(str(bank["cert"]))
            allowed.update(numbers_in(f"{bank['name']} {bank['city']}"))
        if result.get("values"):
            allowed.add(str(len(result["values"])))
        for value in result.get("values", []):
            allowed.update({value["quarter_end"], value["quarter_end"][:4], str(value["banks_counted"])})
        for edge in (result.get("quarter_ends") or {}).values():
            allowed.update({edge, edge[:4]})
    return allowed


def typed_numbers(draft: str, results: list[dict[str, Any]]) -> list[str]:
    """Numbers in the model's draft, outside {F..} placeholders, that it had no right to type."""
    allowed = loose_numbers(results)
    return [n for n in numbers_in(PLACEHOLDER.sub(" ", draft)) if n not in allowed]


def unverified_numbers(final_text: str, results: list[dict[str, Any]]) -> list[str]:
    """Numbers in the final answer that appear in no tool result."""
    known = numbers_in_results(results) | loose_numbers(results)
    return [n for n in numbers_in(final_text) if n not in known]
