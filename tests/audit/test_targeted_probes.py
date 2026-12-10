"""Additional targeted compiler probes discovered after code inspection (P03).

Kept strictly separate from frozen_gold_cases.json so the frozen first-run
baseline accuracy is never distorted.
"""

from __future__ import annotations

import asyncio
import pytest

from app.compiler import compile_rules
from app.models import Compare
from app.translator import RuleCompiler

from .build_frozen_gold_suite import ALL_KEYWORDS


def _compile(text: str):
    spoken = {
        "version": "PROBE-1",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "R-P", "priority": 10, "enabled": True, "text": text}],
    }
    return asyncio.run(compile_rules(RuleCompiler(), spoken)).rules[0]


def test_probe_a_undefined_account_risk_score_must_not_map_to_account_id():
    rule = _compile(
        "If the customer's account risk score is more than 50, "
        "decline it as mule activity, and don't check any further rules."
    )
    assert isinstance(rule.when, Compare)
    assert rule.when.fact not in ALL_KEYWORDS


def test_probe_b_unsupported_device_key_mfs_cashouts_must_not_map_to_cashouts_10m():
    rule = _compile(
        "If the number of earlier MFS cash-outs of the same device in the 10 minutes before this event "
        "is 2 or more, hold it for the analysts as mule activity, and keep checking the rest."
    )
    assert isinstance(rule.when, Compare)
    assert rule.when.fact not in ALL_KEYWORDS


def test_probe_c_hyphenated_first_seen_date_string_eq():
    rule = _compile(
        'If the payee\'s first-seen date is "2026-12-01", '
        "approve it with no fraud reason, and keep checking the rest."
    )
    assert rule.when == Compare("event.counterparty.first_seen", "eq", "2026-12-01")


def test_probe_d_exact_equality_with_days_unit():
    rule = _compile(
        "If the customer's account age is 30 days, "
        "hold it for the analysts as mule activity, and keep checking the rest."
    )
    assert rule.when == Compare("event.customer.account_age_days", "eq", 30)


def test_probe_e_unsupported_exclusive_30m_payee_senders_must_not_map_to_cp_senders_30m():
    rule = _compile(
        "If 3 or more different sender accounts made earlier transfers to the same payee account "
        "in the 30 minutes before this event, not counting this one, "
        "decline it as mule activity, and don't check any further rules."
    )
    assert isinstance(rule.when, Compare)
    assert rule.when.fact not in ALL_KEYWORDS


def test_probe_f_numeric_list_with_taka_unit():
    rule = _compile(
        "If the amount is one of 1000 Taka, 2000 Taka, "
        "hold it for the analysts as mule activity, and keep checking the rest."
    )
    assert rule.when == Compare("event.amount", "in", [1000, 2000])
