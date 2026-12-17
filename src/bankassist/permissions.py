"""Who the caller is, which banks they may see and which documents they may read.

This is the only place that answers "may this caller see this bank?". Every
bank tool calls `require_banks` before it touches the data. Document search
takes the caller's collections and puts them in its query, so a passage
outside them cannot be returned.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from bankassist import config

TENANTS_FILE = config.PROJECT_ROOT / "tenants.yaml"


class PermissionDenied(Exception):
    """The caller asked for a bank that is not on their list."""


class UnknownTenant(Exception):
    """The application named a tenant that tenants.yaml does not define."""


@dataclass(frozen=True)
class Caller:
    tenant: str
    banks: frozenset[int]  # FDIC certificate numbers this caller may see
    collections: frozenset[str] = frozenset()  # document collections this caller may read


def load_caller(tenant: str, path: Path = TENANTS_FILE) -> Caller:
    """Build the caller from the tenant name the application supplied."""
    tenants = yaml.safe_load(path.read_text(encoding="utf-8"))["tenants"]
    if tenant not in tenants:
        raise UnknownTenant(f"no tenant named {tenant!r}")
    entry = tenants[tenant]
    return Caller(tenant, frozenset(entry["banks"]), frozenset(entry.get("document_collections", [])))


def require_banks(caller: Caller, certs: list[int]) -> None:
    """Raise unless the caller may see every one of these banks.

    The message does not say whether a refused number is a real bank, so a
    refusal reveals nothing about banks outside the caller's list.
    """
    refused = sorted(set(certs) - caller.banks)
    if refused:
        raise PermissionDenied(
            f"certificate number(s) {refused} are not among the banks this caller may see"
        )
