"""Read metrics.yaml and refuse it if anything in it is wrong.

Nothing else in the project decides what a metric is. If this file loads, each
metric names only fields that are loaded, and its formula has a known shape.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from bankassist import config, fields

METRICS_FILE = config.PROJECT_ROOT / "metrics.yaml"
KINDS = {"amount", "ratio"}
UNITS = {"usd_thousands", "percent"}
DIMENSIONS = {"bank", "state", "quarter"}
REQUIRED_KEYS = {
    "label", "definition", "kind", "formula", "unit", "decimals", "grain", "dimensions",
    "fdic_published",
}


class MetricsFileError(ValueError):
    """metrics.yaml is not acceptable. The message lists every problem found."""


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    definition: str  # plain-English definition shown beside each figure (see the note in metrics.yaml)
    kind: str  # "amount" or "ratio"
    numerator: str  # FDIC field name
    denominator: str | None  # FDIC field name; None for an amount
    multiply_by: int
    unit: str
    decimals: int
    grain: str
    dimensions: tuple[str, ...]
    fdic_published: str | None  # the FDIC's own version of this ratio, if any
    denominator_name: str | None = None  # plain words for the denominator, for messages

    @property
    def formula_text(self) -> str:
        if self.denominator is None:
            return f"sum({self.numerator})"
        return f"{self.multiply_by} * sum({self.numerator}) / sum({self.denominator})"


@dataclass(frozen=True)
class MetricSet:
    version: str  # changes whenever metrics.yaml changes
    metrics: dict[str, Metric]
    field_notes: dict[str, dict[str, Any]]  # FDIC title, description and what we checked


def load_metrics(path: Path = METRICS_FILE) -> MetricSet:
    raw = path.read_bytes()
    document = yaml.safe_load(raw)
    field_notes: dict[str, dict[str, Any]] = document.get("fields") or {}
    problems: list[str] = []
    metrics: dict[str, Metric] = {}
    for name, entry in (document.get("metrics") or {}).items():
        found = _check(name, entry, field_notes)
        problems.extend(found)
        if not found:
            formula = entry["formula"]
            metrics[name] = Metric(
                name=name,
                label=entry["label"],
                definition=entry["definition"].strip(),
                kind=entry["kind"],
                numerator=formula["numerator"],
                denominator=formula.get("denominator"),
                multiply_by=formula.get("multiply_by", 1),
                unit=entry["unit"],
                decimals=entry["decimals"],
                grain=entry["grain"],
                dimensions=tuple(entry["dimensions"]),
                fdic_published=entry["fdic_published"],
                denominator_name=(field_notes.get(formula.get("denominator")) or {}).get("plain_name"),
            )
    if not metrics and not problems:
        problems.append("the file defines no metrics")
    if problems:
        raise MetricsFileError("; ".join(problems))
    return MetricSet(hashlib.sha256(raw).hexdigest()[:12], metrics, field_notes)


def _check(name: str, entry: Any, field_notes: dict[str, Any]) -> list[str]:
    """Every problem with one metric entry, as readable sentences."""
    if not isinstance(entry, dict):
        return [f"{name}: entry is not a mapping"]
    missing = REQUIRED_KEYS - entry.keys()
    extra = entry.keys() - REQUIRED_KEYS
    if missing or extra:
        return [f"{name}: missing keys {sorted(missing)}, unknown keys {sorted(extra)}"]

    problems: list[str] = []
    formula = entry["formula"] if isinstance(entry["formula"], dict) else {}
    used = [formula.get("numerator"), formula.get("denominator")]
    if entry["kind"] not in KINDS:
        problems.append(f"{name}: kind must be one of {sorted(KINDS)}")
    if formula.keys() - {"numerator", "denominator", "multiply_by"} or not used[0]:
        problems.append(f"{name}: formula needs a numerator, and optionally denominator and multiply_by")
    if (entry["kind"] == "ratio") != bool(used[1]):
        problems.append(f"{name}: a ratio has a denominator and an amount does not")
    for field in filter(None, used):
        if not isinstance(field, str):
            problems.append(f"{name}: formula fields must be FDIC field names")
            continue
        if field not in fields.FINANCIAL_FIELDS:
            problems.append(f"{name}: {field} is not a loaded FDIC field")
        if field not in field_notes:
            problems.append(f"{name}: {field} has no entry under `fields`")
    if not isinstance(formula.get("multiply_by", 1), int):
        problems.append(f"{name}: multiply_by must be a whole number")
    if entry["unit"] not in UNITS:
        problems.append(f"{name}: unit must be one of {sorted(UNITS)}")
    if not isinstance(entry["decimals"], int) or not 0 <= entry["decimals"] <= 6:
        problems.append(f"{name}: decimals must be a whole number from 0 to 6")
    if not isinstance(entry["definition"], str):
        problems.append(f"{name}: definition must be text (it may be empty for now)")
    if not entry["dimensions"] or set(entry["dimensions"]) - DIMENSIONS:
        problems.append(f"{name}: dimensions must come from {sorted(DIMENSIONS)}")
    published = entry["fdic_published"]
    if published is not None and published not in fields.FINANCIAL_PUBLISHED_RATIO_FIELDS:
        problems.append(f"{name}: {published} is not a loaded FDIC published ratio")
    return problems
