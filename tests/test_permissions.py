"""The permission rule by itself: a caller, a list, and a check. No database."""

from __future__ import annotations

import pytest

from bankassist.permissions import PermissionDenied, UnknownTenant, load_caller, require_banks


def test_the_two_tenants_see_different_overlapping_lists() -> None:
    wisconsin, regional = load_caller("wisconsin_desk"), load_caller("regional_desk")
    assert (len(wisconsin.banks), len(regional.banks)) == (150, 40)
    assert len(wisconsin.banks & regional.banks) == 20
    assert 20296 in wisconsin.banks and 20296 in regional.banks  # Johnson Bank, WI
    assert 27210 in regional.banks and 27210 not in wisconsin.banks  # InterBank, OK
    assert 34799 in wisconsin.banks and 34799 not in regional.banks  # a small WI trust company


def test_an_undefined_tenant_cannot_become_a_caller() -> None:
    with pytest.raises(UnknownTenant):
        load_caller("admin")


def test_banks_on_the_list_pass() -> None:
    require_banks(load_caller("wisconsin_desk"), [20296, 34799])


def test_one_bank_off_the_list_refuses_the_whole_request() -> None:
    with pytest.raises(PermissionDenied, match=r"\[27210\]"):
        require_banks(load_caller("wisconsin_desk"), [20296, 27210])


def test_a_refusal_reads_the_same_for_a_real_bank_and_a_made_up_number() -> None:
    caller = load_caller("wisconsin_desk")
    messages = []
    for cert in (27210, 999_999_999):  # a real Oklahoma bank; no such bank
        with pytest.raises(PermissionDenied) as refusal:
            require_banks(caller, [cert])
        messages.append(str(refusal.value).replace(str(cert), "N"))
    assert messages[0] == messages[1]
