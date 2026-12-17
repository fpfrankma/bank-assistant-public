"""Field names are never guessed: each one must appear, with the same title,
in the FDIC's own definition files, and as a column in the schema."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from bankassist import fields

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "reference" / "fdic_api"


def load_definitions(filename: str) -> dict[str, dict]:
    document = yaml.safe_load((REFERENCE / filename).read_text(encoding="utf-8"))
    return document["properties"]["data"]["properties"]


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("institution_properties.yaml", fields.INSTITUTION_FIELDS),
        ("risview_properties.yaml", fields.FINANCIAL_FIELDS),
    ],
)
def test_every_field_exists_with_the_recorded_title(filename: str, expected: dict[str, str]) -> None:
    definitions = load_definitions(filename)
    for name, title in expected.items():
        assert name in definitions, f"{name} is not defined in {filename}"
        assert definitions[name]["title"] == title, f"title of {name} differs from {filename}"


@pytest.mark.parametrize(
    ("table", "expected"),
    [("institutions", fields.INSTITUTION_FIELDS), ("financials", fields.FINANCIAL_FIELDS)],
)
def test_schema_columns_match_the_field_list(table: str, expected: dict[str, str]) -> None:
    schema = (ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    body = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);", schema, re.S).group(1)
    columns = re.findall(r"^\s{4}([a-z0-9]+)\s+(?:integer|numeric|text|date)", body, re.M)
    assert columns == [name.lower() for name in expected]
