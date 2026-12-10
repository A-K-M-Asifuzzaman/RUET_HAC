"""Standalone reproduction tests for the QA bugs found against commit 9841238.

Run with:
    python -m pytest -v tests/test_qa_repro.py
"""

from app.rules import ActiveRules
from app.models import CompiledRuleset, Outcome
from app.translator import RuleCompiler, translate


def test_qa_01_and_this_one_self_inclusive_features() -> None:
    """BUG-1: '(and this one)' must compile to f.agents_90m and f.card_max_120m (not undefined.*)."""
    when_agents, _, _ = translate(
        "If the number of different MFS agents among earlier MFS cash-outs (and this one) "
        "of the same account in the 90 minutes before this event is 2 or more, "
        "hold it for the analysts as an account takeover, and don't check any further rules."
    )
    assert when_agents.fact == "f.agents_90m", f"got {when_agents.fact}"

    when_card, _, _ = translate(
        "If the largest amount among earlier card payments (and this one) "
        "of the same card in the 120 minutes before this event is 100 or more, "
        "hold it for the analysts as card testing, and don't check any further rules."
    )
    assert when_card.fact == "f.card_max_120m", f"got {when_card.fact}"


def test_qa_02_account_age_in_days() -> None:
    """BUG-2: 'account's age in days' must map to event.customer.account_age_days, not age_band."""
    when, _, _ = translate(
        "If the account's age in days is more than -5, "
        "hold it for the analysts as dormant reactivation, and don't check any further rules."
    )
    assert when.fact == "event.customer.account_age_days", f"got {when.fact}"


def test_qa_03_last_activity_before_tonight() -> None:
    """BUG-3: Official wording 'last activity before tonight' must map to event.customer.last_active_days."""
    when, _, _ = translate(
        "If days since the customer's last activity before tonight is 90 or more, "
        "hold it for the analysts as dormant reactivation, and don't check any further rules."
    )
    assert when.fact == "event.customer.last_active_days", f"got {when.fact}"


def test_qa_04_usual_city_or_district() -> None:
    """BUG-4: Official wording 'the customer's usual city or district' must not fail with 422."""
    when, _, _ = translate(
        'If the customer\'s usual city or district is "Dhaka", '
        "hold it for the analysts as mule activity, and don't check any further rules."
    )
    assert when.fact == "event.customer.home_geo", f"got {when.fact}"
    assert when.value == "Dhaka"


def test_qa_05_beneficiary_bank_and_name() -> None:
    """BUG-5: 'saved payee's bank/name' must map to event.beneficiary.*, not event.counterparty.*."""
    when_bank, _, _ = translate(
        'If the saved payee\'s bank is "BRAC", '
        "hold it for the analysts as mule activity, and don't check any further rules."
    )
    assert when_bank.fact == "event.beneficiary.bank", f"got {when_bank.fact}"

    when_name, _, _ = translate(
        'If the saved payee\'s name is "Ali", '
        "hold it for the analysts as mule activity, and don't check any further rules."
    )
    assert when_name.fact == "event.beneficiary.name", f"got {when_name.fact}"


def test_qa_06_multi_rule_severity_precedence_and_none_reason() -> None:
    """RISK-6: When HOLD (stop=false) matches before DECLINE (freeze=true), DECLINE should win."""
    import asyncio
    import datetime as dt
    from zoneinfo import ZoneInfo
    from app.features import FactContext
    from app.models import Event

    compiler = RuleCompiler()
    compiled = asyncio.run(
        compiler.compile(
            {
                "version": "R-TEST",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-HOLD",
                        "priority": 10,
                        "enabled": True,
                        "text": "If the amount is 1000 Taka or more, hold it for the analysts as social engineering scam, and keep checking the rest.",
                    },
                    {
                        "id": "R-DEC",
                        "priority": 20,
                        "enabled": True,
                        "text": "If the amount is 2000 Taka or more, decline it as mule activity and freeze the account, and don't check any further rules.",
                    },
                ],
            }
        )
    )
    active = ActiveRules(compiled)
    ev = Event(
        session_id="S-1",
        seq=2,
        kind="TRANSFER",
        ts=dt.datetime(2026, 12, 10, 22, 5, 0, tzinfo=ZoneInfo("Asia/Dhaka")),
        data={"amount": 5000, "account_id": "A-1", "customer": {"avg_monthly_out": 10000, "home_geo": "Dhaka"}},
    )
    res = active.evaluate(FactContext(ev, [], 50000, set()))
    assert res.matched == ["R-HOLD", "R-DEC"]
    assert res.decision == "DECLINE", f"expected DECLINE > HOLD, got {res.decision}"
    assert res.freeze is True
