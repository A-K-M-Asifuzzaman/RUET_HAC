"""Regression cases for the three P05 compiler findings."""

import pytest

from app.models import Compare
from app.rules import same_value
from app.translator import translate


OUTGOING = "(transfers, MFS cash-outs, card payments or bill payments)"
OUTCOME = "hold it for the analysts as mule activity, and keep checking the rest."


@pytest.mark.parametrize(("condition", "fact", "op", "value"), [
    ("the combined amount of earlier transfers from this customer's account to payees this customer "
     "has not paid before in the 90 minutes before this one is more than 71620 Taka",
     "f.out_new_sum_90m", "gt", 71620),
    ("the sum of earlier transfers from the same source account to payees the customer had never paid "
     "before in the 90 minutes before this one is at least 23456 Taka", "f.out_new_sum_90m", "gte", 23456),
    (f"this customer's account already made 8 earlier outgoing payments {OUTGOING} "
     "in the 15 minutes before this one", "f.out_count_15m", "eq", 8),
    ("the number of earlier card payments grouped by this card in the 5 minutes before this one is 9",
     "f.card_cnt_5m", "eq", 9),
    ("the number of earlier bill payments grouped by terminal in the 20 minutes before this one is 3",
     None, "eq", 3),
    ("the same device had 4 earlier card payments in the 5 minutes before this one", None, "eq", 4),
    ("the number of earlier cash-outs on the same account in the 10 minutes before this one, "
     "including this one, is 3", None, "eq", 3),
    ("the account's daily withdrawal ceiling is no more than 47230 Taka", None, "lte", 47230),
    ("the merchant's settlement amount is 71250 Taka or less", None, "lte", 71250),
    ("the customer's credit limit equals 62400 Taka", None, "eq", 62400),
    ("the value of this transfer is less than 731 Taka", "event.amount", "lt", 731),
    ('the transfer amount is not equal to the string "  731 Taka  "', "event.amount", "neq", "  731 Taka  "),
    ("the same device had more than 3 earlier transfers or MFS cash-outs worth at least 10000 Taka "
     "in the 60 minutes before this one", "f.dev_big_60m", "gt", 3),
    ("the same card made at least 4 earlier card payments worth no more than 100 Taka "
     "in the 10 minutes before this one", "f.small_card_10m", "gte", 4),
])
def test_grounding(condition, fact, op, value):
    when, _, _ = translate(f"If {condition}, {OUTCOME}")
    assert isinstance(when, Compare)
    if fact is None:
        assert when.fact.startswith("undefined.")
    else:
        assert when.fact == fact
    assert when.op == op
    assert same_value(when.value, value)


def test_outcome_first_intro():
    when, _, _ = translate(
        "Hold it for the analysts as mule activity. Keep checking the rest. "
        "This happens when the same card had fewer than 4 earlier card payments "
        "in the 15 minutes before this one."
    )
    assert when == Compare("f.card_txn_15m", "lt", 4)
