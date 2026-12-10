"""P06.2.1: money comparisons keep their Taka unit whichever side the comparison word is on.

Expected ASTs are written by hand from the Rule Language feature table, not produced by the compiler.
"""

import pytest

from app.models import Compare
from app.translator import translate

OUT4 = "earlier transfers, MFS cash-outs, card payments or bill payments"
UNDEFINED = "undefined"

CASES = [
    # Word-first monetary totals (the repaired path).
    (f"this account sent more than 20000 Taka in {OUT4} in the 30 minutes before this event", "f.out_sum_30m", "gt", 20000),
    (f"this account sent at least 50000 Taka in {OUT4} in the 60 minutes before this event", "f.out_sum_60m", "gte", 50000),
    (f"this account sent no more than 10000 Taka in {OUT4} in the 15 minutes before this event", "f.out_sum_15m", "lte", 10000),
    (f"this account sent less than 5000 Taka in {OUT4} in the 90 minutes before this event", "f.out_sum_90m", "lt", 5000),
    ("this account sent no less than 45000 Taka in earlier transfers to payees this customer has never paid before"
     " in the 90 minutes before this event", "f.out_new_sum_90m", "gte", 45000),
    ("this account sent at most 30000 Taka in earlier transfers to new payees in the 90 minutes before this event",
     "f.out_new_sum_90m", "lte", 30000),
    (f"this account sent greater than 80000 Taka in {OUT4} in the 30 minutes before this one, including this one",
     "f.out_sum_30m_inc", "gt", 80000),
    ("this customer moved more than 30000 Taka in transfers and logins in the 60 minutes before this one",
     "f.cust_amt_60m", "gt", 30000),
    # Number-first monetary total (already supported).
    (f"this account sent 20000 Taka or more in {OUT4} in the 30 minutes before this event", "f.out_sum_30m", "gte", 20000),
    # Unsupported window or event types: no such feature, so undefined.
    (f"this account sent more than 20000 Taka in {OUT4} in the 45 minutes before this event", UNDEFINED, "gt", 20000),
    ("this account sent more than 20000 Taka in earlier transfers or MFS cash-outs in the 30 minutes before this event",
     UNDEFINED, "gt", 20000),
    # Counts stay counts.
    (f"this account made more than 3 {OUT4} in the 10 minutes before this event", "f.out_count_10m", "gt", 3),
    ("the same device made at least 3 earlier transfers or MFS cash-outs each of at least 10000 Taka"
     " in the 60 minutes before this event", "f.dev_big_60m", "gte", 3),
    # Maximum-amount features.
    ("the largest earlier transfer in the 60 minutes before this event was more than 40000 Taka", "f.tr_max_60m", "gt", 40000),
    ("the largest earlier MFS cash-out in the 45 minutes before this event is at least 20000 Taka",
     "f.cash_max_45m", "gte", 20000),
    # Current-event amount and an unknown monetary attribute.
    ("the amount is more than 5000 Taka", "event.amount", "gt", 5000),
    ("the customer's monthly salary cap is more than 200000 Taka", UNDEFINED, "gt", 200000),
]


@pytest.mark.parametrize(("text", "fact", "op", "value"), CASES, ids=[str(i) for i in range(len(CASES))])
def test_money_comparison(text, fact, op, value):
    when, _, _ = translate(f"If {text}, hold it for the analysts as mule activity, and keep checking the rest.")
    assert isinstance(when, Compare), when
    got = UNDEFINED if when.fact.startswith("undefined.") else when.fact
    assert (got, when.op, when.value, type(when.value)) == (fact, op, value, int)
