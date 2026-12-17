"""The tools' names, descriptions and input schemas.

These are what the model is shown, and what every call's arguments are checked
against. No schema has a field for the caller's identity: the application
supplies that, so the model has no way to state or change it.
"""

from __future__ import annotations

from typing import Any

from bankassist import config

MAX_BANKS_PER_CALL = 25
QUARTER_END_PATTERN = r"^\d{4}-(03-31|06-30|09-30|12-31)$"


def tool_schemas(metric_names: list[str]) -> dict[str, dict[str, Any]]:
    """Tool name -> {"description", "input_schema"}. The metric menu is filled in."""
    return {
        "find_bank": {
            "description": (
                "Look up banks by name among the banks this caller may see. Returns each "
                "match's FDIC certificate number, which get_metric needs."
            ),
            "input_schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name"],
                "properties": {
                    "name": {"type": "string", "minLength": 2, "maxLength": 80,
                             "description": "All or part of the bank's name."},
                    "state": {"type": "string", "enum": list(config.STATES)},
                },
            },
        },
        "list_metrics": {
            "description": (
                "List the metrics that can be reported, with their definitions, formulas and "
                "units, and the quarter ends that are loaded."
            ),
            "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
        },
        "get_metric": {
            "description": (
                "Get one metric for one bank, for a group of banks, or for all of the "
                "caller's banks in a state, at one or more quarter ends. A group or state "
                "value is total numerator over total denominator. Give either certs or state. "
                "With more than one quarter end, the result also gives the change from the first to the last."
            ),
            "input_schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["metric"],
                "properties": {
                    "metric": {"type": "string", "enum": metric_names},
                    "certs": {
                        "type": "array",
                        "items": {"type": "integer", "minimum": 1},
                        "minItems": 1,
                        "maxItems": MAX_BANKS_PER_CALL,
                        "uniqueItems": True,
                        "description": "FDIC certificate numbers, from find_bank.",
                    },
                    "state": {"type": "string", "enum": list(config.STATES)},
                    "end_quarter": {
                        "type": "string",
                        "pattern": QUARTER_END_PATTERN,
                        "description": "Last quarter end wanted, YYYY-MM-DD. Default: the latest loaded.",
                    },
                    "start_quarter": {
                        "type": "string",
                        "pattern": QUARTER_END_PATTERN,
                        "description": "First quarter end wanted, YYYY-MM-DD. Use it with end_quarter for a "
                                       "period between two dates. Do not give quarters as well.",
                    },
                    "quarters": {
                        "type": "integer", "minimum": 1, "maximum": config.QUARTERS,
                        "description": "How many quarter ends, counting back from end_quarter. Default 1.",
                    },
                },
                "oneOf": [{"required": ["certs"]}, {"required": ["state"]}],
                "not": {"required": ["start_quarter", "quarters"]},
            },
        },
        "search_guidance": {
            "description": (
                "Search stored regulator documents (Call Report instructions, FDIC and FFIEC "
                "definitions and guidance) for passages about how something is defined or "
                "reported. Returns the passages that pass a relevance threshold, or none."
            ),
            "input_schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["query"],
                "properties": {
                    "query": {"type": "string", "minLength": 3, "maxLength": 300,
                              "description": "What to look for, as a plain question or phrase."},
                },
            },
        },
    }
