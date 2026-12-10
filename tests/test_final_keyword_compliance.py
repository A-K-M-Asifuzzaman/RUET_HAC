"""Final keyword-table compliance regressions. Expected ASTs are written by hand from the Rule Language keyword table."""

import pytest

from app.models import AnyOf, Compare
from app.translator import translate

OUT4 = "earlier transfers, MFS cash-outs, card payments or bill payments"
UNDEFINED = "undefined"

CASES = [
    # 1. "(and this one)" is explicit current-event inclusion on every inclusive feature.
    ("the number of different MFS agents this account cashed out through in the 90 minutes before this event (and this one) is 3 or more",
     Compare("f.agents_90m", "gte", 3)),
    ("the largest card payment by this card in the 120 minutes before this event (and this one) is more than 5000 Taka",
     Compare("f.card_max_120m", "gt", 5000)),
    (f"this account sent more than 80000 Taka in {OUT4} in the 30 minutes before this event (and this one)",
     Compare("f.out_sum_30m_inc", "gt", 80000)),
    ("the number of different accounts that sent transfers to this payee in the 15 minutes before this event (and this one) is 4 or more",
     Compare("f.senders_15m", "gte", 4)),
    # Counterexample: without inclusion the 90-minute agent count is not a defined feature.
    ("the number of different MFS agents this account cashed out through in the 90 minutes before this event is 3 or more",
     Compare(UNDEFINED, "gte", 3)),
    # 2. Account age in days, including negative integers.
    ("the account's age in days is less than 30", Compare("event.customer.account_age_days", "lt", 30)),
    ("the account's age in days is more than -1", Compare("event.customer.account_age_days", "gt", -1)),
    ('the customer\'s age band is "18-25"', Compare("event.customer.age_band", "eq", "18-25")),
    # 3. Days since last activity before tonight.
    ("the days since the customer's last activity before tonight is 30 or more",
     Compare("event.customer.last_active_days", "gte", 30)),
    # 4. "city or district" is one geographic description; real ORs still split.
    ("the geo is not the customer's usual city or district", Compare("txn.geo_is_home", "eq", False)),
    ("the event geo differs from the customer's home city/district", Compare("txn.geo_is_home", "eq", False)),
    ('the customer\'s usual city or district is "Dhaka"', Compare("event.customer.home_geo", "eq", "Dhaka")),
    ('the geo is "Dhaka" or the geo is "Khulna"',
     AnyOf((Compare("event.geo", "eq", "Dhaka"), Compare("event.geo", "eq", "Khulna")))),
    # 5. Saved payee details are beneficiary fields; ordinary payee fields stay on the counterparty.
    ('the saved payee bank is "BRAC"', Compare("event.beneficiary.bank", "eq", "BRAC")),
    ('the saved payee name is "Rahim"', Compare("event.beneficiary.name", "eq", "Rahim")),
    ('the saved payee account is "ACC-9"', Compare("event.beneficiary.account_id", "eq", "ACC-9")),
    ('the payee bank is "BRAC"', Compare("event.counterparty.bank", "eq", "BRAC")),
    ('the payee name is "Rahim"', Compare("event.counterparty.name", "eq", "Rahim")),
]


def normal(node):
    if isinstance(node, Compare):
        fact = UNDEFINED if node.fact.startswith("undefined.") else node.fact
        return ("cmp", fact, node.op, node.value, type(node.value))
    return (type(node).__name__, tuple(normal(child) for child in node.children))


@pytest.mark.parametrize(("text", "expected"), CASES, ids=[str(i) for i in range(len(CASES))])
def test_keyword_compliance(text, expected):
    when, _, _ = translate(f"If {text}, hold it for the analysts as mule activity, and keep checking the rest.")
    assert normal(when) == normal(expected)
