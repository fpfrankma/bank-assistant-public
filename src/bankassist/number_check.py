"""The number checks.

A "number" is a run of digits, with optional thousands commas and decimals,
that does not directly follow a letter or underscore. So "1.30", "7,194,646"
and the "1" in "1st" are numbers; the digits in "F1", "ASSET5" and "Q3" are
not. A date written YYYY-MM-DD counts as one number.

    numbers_in            every number in a text
    numbers_in_results    every number anywhere in the tool results
    missing_from          numbers in a text that are not in a given set
"""

from __future__ import annotations

import re
from typing import Any

NUMBER = re.compile(r"\d{4}-\d{2}-\d{2}|(?<![A-Za-z_\d])\d+(?:,\d{3})*(?:\.\d+)?")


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


def missing_from(text: str, known: set[str]) -> list[str]:
    """Numbers in the text that are not in the known set."""
    return [number for number in numbers_in(text) if number not in known]
