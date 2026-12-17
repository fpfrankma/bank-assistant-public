"""metrics.yaml: it loads, it matches the FDIC's own definitions, and a bad
file is refused."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from bankassist.metrics import METRICS_FILE, MetricsFileError, load_metrics

REFERENCE = Path(__file__).resolve().parents[1] / "reference" / "fdic_api" / "risview_properties.yaml"
THE_TEN = [
    "total_assets", "total_deposits", "total_loans", "loan_to_deposit_ratio",
    "net_interest_margin", "return_on_assets", "return_on_equity",
    "noncurrent_loans_ratio", "net_charge_off_rate", "efficiency_ratio",
]


@pytest.fixture(scope="module")
def fdic() -> dict[str, dict]:
    document = yaml.safe_load(REFERENCE.read_text(encoding="utf-8"))
    return document["properties"]["data"]["properties"]


def squash(text: str | None) -> str | None:
    return None if text is None else " ".join(text.split())


def test_the_file_defines_exactly_the_ten_metrics() -> None:
    metric_set = load_metrics()
    assert list(metric_set.metrics) == THE_TEN
    assert len(metric_set.version) == 12


def test_field_titles_and_descriptions_are_the_fdics_own_words(fdic) -> None:
    for name, note in load_metrics().field_notes.items():
        assert note["fdic_title"] == fdic[name]["title"], name
        assert squash(note["fdic_description"]) == squash(fdic[name].get("description")), name


def test_each_ratio_uses_the_fdics_own_numerator_and_denominator(fdic) -> None:
    """Where the FDIC file states a formula for its published ratio, ours is the same."""
    checked = []
    for metric in load_metrics().metrics.values():
        if metric.fdic_published is None:
            continue
        mapping = fdic[metric.fdic_published]["x-source-mapping"][0]
        if "formula" not in mapping:
            continue  # ROE: the FDIC file gives the value with no formula
        parameters = mapping["formula"]["parameters"]
        assert mapping["formula"]["type"] == "percentage"
        assert (metric.numerator, metric.denominator) == (
            parameters["numerator"], parameters["denominator"],
        ), metric.name
        assert metric.multiply_by == 100
        checked.append(metric.name)
    assert len(checked) == 6


def test_every_metric_has_a_definition() -> None:
    missing = [m.name for m in load_metrics().metrics.values() if not m.definition]
    assert not missing, f"no definition yet: {missing}"


def broken_file(tmp_path: Path, change) -> Path:
    document = yaml.safe_load(METRICS_FILE.read_text(encoding="utf-8"))
    change(document["metrics"])
    path = tmp_path / "metrics.yaml"
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    return path


def set_key(metric: str, key: str, value):
    return lambda metrics: metrics[metric].__setitem__(key, value)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (set_key("total_assets", "formula", {"numerator": "ASSETS"}), "ASSETS is not a loaded FDIC field"),
        (set_key("total_assets", "formula", {"numerator": "ASSET; DROP TABLE financials"}), "not a loaded FDIC field"),
        (set_key("return_on_assets", "formula", {"numerator": "NETINCA"}), "a ratio has a denominator"),
        (set_key("total_assets", "formula", {"numerator": "ASSET", "denominator": "DEP"}), "an amount does not"),
        (set_key("total_assets", "unit", "dollars"), "unit must be one of"),
        (set_key("total_assets", "decimals", 2.5), "decimals must be a whole number"),
        (set_key("total_assets", "sql", "SELECT 1"), "unknown keys ['sql']"),
        (set_key("return_on_assets", "fdic_published", "ASSET"), "not a loaded FDIC published ratio"),
        (set_key("total_assets", "dimensions", ["bank", "branch"]), "dimensions must come from"),
        (lambda metrics: metrics.clear(), "defines no metrics"),
    ],
)
def test_a_bad_file_is_refused_with_a_reason(tmp_path: Path, change, message: str) -> None:
    with pytest.raises(MetricsFileError) as error:
        load_metrics(broken_file(tmp_path, change))
    assert message in str(error.value)


def test_the_version_changes_when_the_file_changes(tmp_path: Path) -> None:
    changed = broken_file(tmp_path, set_key("total_assets", "label", "Assets"))
    assert load_metrics(changed).version != load_metrics().version
