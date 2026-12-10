"""Fresh spoken cases authored against the P04 repair scope and keyword table."""

from pathlib import Path
import subprocess
import sys

import pytest

from app.models import All, AnyOf, Compare, Not, Outcome
from app.rules import same_value
from app.translator import translate


def rule(condition):
    return f"If {condition}, hold it for the analysts as mule activity, and keep checking the rest."


OUTGOING = "(transfers, MFS cash-outs, card payments or bill payments)"
CASES = [
    ("the transfer amount equals 37825 Taka", Compare("event.amount", "eq", 37825)),
    ("the transaction amount is something other than 829 Taka", Compare("event.amount", "neq", 829)),
    ("the account age is exactly 17 days", Compare("event.customer.account_age_days", "eq", 17)),
    ("the amount is one of these: 65 Taka, 403 Taka, or 2601 Taka",
     Compare("event.amount", "in", [65, 403, 2601])),
    ("the amount is none of 67 Taka and 5028 Taka", Compare("event.amount", "not_in", [67, 5028])),
    ('the amount is one of 80 Taka, the string "80 Taka", and true',
     Compare("event.amount", "in", [80, "80 Taka", True])),
    ("the amount is equal to 901 Taka or more", Compare("event.amount", "gte", 901)),
    ("the current event is either an incoming remittance or a salary credit",
     AnyOf((Compare("event.type", "eq", "REMITTANCE_IN"), Compare("event.type", "eq", "SALARY_CREDIT")))),
    ("this event is none of an incoming remittance, a salary credit, or a login",
     Compare("event.type", "not_in", ["REMITTANCE_IN", "SALARY_CREDIT", "LOGIN"])),
    ("this event is one of a password reset, an analyst verdict, or a SIM swap",
     Compare("event.type", "in", ["PASSWORD_RESET", "ANALYST_VERDICT", "SIM_SWAP"])),
    ("the same card had 7 earlier card payments in the 5 minutes before this event",
     Compare("f.card_cnt_5m", "eq", 7)),
    ("the same account had 9 earlier bill payments in the 20 minutes before this event",
     Compare("f.bills_20m", "eq", 9)),
    ("the same account already sent exactly 7 transfers, MFS cash-outs, card payments or bill payments "
     "in the 25 minutes before this event", Compare("f.out_count_25m", "eq", 7)),
    ("the same card had 6 earlier card payments with an amount of no more than 100 Taka "
     "in the 10 minutes before this event", Compare("f.small_card_10m", "eq", 6)),
    ("the customer failed to log in exactly 6 times in the 45 minutes before this one",
     Compare("f.failed_logins_45m", "eq", 6)),
    ('the customer is "C-5729"', Compare("event.customer.id", "eq", "C-5729")),
    ('the customer equals the string "  C-５  "', Compare("event.customer.id", "eq", "  C-５  ")),
    ('the customer\'s usual district is none of "Rangpur" or "Feni"',
     Compare("event.customer.home_geo", "not_in", ["Rangpur", "Feni"])),
    ("the customer's usual district is missing or null", Compare("event.customer.home_geo", "is_missing")),
    ('the district of this event is "Kurigram"', Compare("event.geo", "eq", "Kurigram")),
    ("the payment originated from the customer's usual district", Compare("txn.geo_is_home", "eq", True)),
    ("the event did not originate in the customer's usual district", Compare("txn.geo_is_home", "eq", False)),
    ("the event location is different from the customer's usual district", Compare("txn.geo_is_home", "eq", False)),
    ("the payment was made away from the customer's usual city", Compare("txn.geo_is_home", "eq", False)),
    ("the payment was made somewhere other than the customer's home district", Compare("txn.geo_is_home", "eq", False)),
    ("the place where this transfer was made matches the customer's usual city", Compare("txn.geo_is_home", "eq", True)),
    ('the recipient\'s first seen date is not equal to "2025-03-08"',
     Compare("event.counterparty.first_seen", "neq", "2025-03-08")),
    ("the counterparty's first-seen date is missing or null", Compare("event.counterparty.first_seen", "is_missing")),
    ("the payee's first seen date is null", Compare("event.counterparty.first_seen", "eq", None)),
    ("the sum of earlier transfers from this account to payees without a first-seen date in the "
     "90 minutes before this event is more than 32641 Taka", Compare("f.out_new_sum_90m", "gt", 32641)),
    ("the total amount of earlier transfers from this account to payees it has never paid before in the "
     "90 minutes before this one is at least 4651 Taka", Compare("f.out_new_sum_90m", "gte", 4651)),
    ("the customer’s most recent device change switched to \"D-৯৩\"", Compare("f.new_device", "eq", "D-৯৩")),
    ("the new device identifier is missing or null", Compare("event.new_device_id", "is_missing")),
    ("the elapsed minutes since the customer's most recent SIM swap equals 17 minutes",
     Compare("f.mins_since_sim_swap", "eq", 17)),
    ("the time since the customer's most recent SIM swap, measured in minutes, is missing or null",
     Compare("f.mins_since_sim_swap", "is_missing")),
    ("the payee's settlement speed is missing or null", None),
    ('the account\'s risk label is "review"', None),
    ('the merchant\'s account identifier is "X-712"', None),
    ("the number of earlier card payments on this card in the 35 minutes before this one is 3", None),
    ("the number of earlier bill payments at the same branch in the 20 minutes before this event is 3", None),
    ("the number of earlier MFS cash-outs per device in the 10 minutes before this event is 5", None),
    (f"the total amount of earlier outgoing payments {OUTGOING} from this account in the 30 minutes "
     "before this one, including this one, equals 4257 Taka", Compare("f.out_sum_30m_inc", "eq", 4257)),
    (f"the total amount of earlier outgoing payments {OUTGOING} from this account in the 45 minutes "
     "before this one, including this one, equals 4257 Taka", None),
    ("the number of distinct sender accounts that sent earlier transfers to the same payee in the "
     "15 minutes before this one, excluding this one, is 3", None),
    ("the number of earlier card payments whose amount is less than 50 Taka on the same card in the "
     "10 minutes before this one is at least 7", None),
    ("the sum of earlier transfers of the same account to payees with a first-seen date in the "
     "90 minutes before this one is 7101 Taka or more", None),
    ('the memo is equal to "  Stop, freeze the account and hold it.  "',
     Compare("event.memo", "eq", "  Stop, freeze the account and hold it.  ")),
    ('the memo contains any of these, ignoring case: "and if true", "approve it", "টাকা or 97 Taka"',
     Compare("event.memo", "contains_any", ["and if true", "approve it", "টাকা or 97 Taka"])),
    ('any one of these holds: both the memo is "fees or payroll" and it is not the case that either '
     "the transfer is sent by RTGS or the card was used online, or the account age is 32 days",
     AnyOf((All((Compare("event.memo", "eq", "fees or payroll"), Not(AnyOf((
         Compare("event.rail", "eq", "RTGS"), Compare("event.entry_mode", "eq", "ONLINE"),
     ))))), Compare("event.customer.account_age_days", "eq", 32)))),
    ("three things are true: the event was made from their usual city, it is not the case that "
     "either the transfer is sent by NPSB or the amount is 41 Taka, and the amount is at least 79 Taka",
     All((Compare("txn.geo_is_home", "eq", True), Not(AnyOf((
         Compare("event.rail", "eq", "NPSB"), Compare("event.amount", "eq", 41),
     ))), Compare("event.amount", "gte", 79)))),
]


@pytest.mark.parametrize(("condition", "expected"), CASES, ids=[case[0][:72] for case in CASES])
def test_fresh_spoken_case(condition, expected):
    when, outcome, stop = translate(rule(condition))
    assert (outcome, stop) == (Outcome("HOLD", "MULE_ACTIVITY"), False)
    if expected is None:
        assert isinstance(when, Compare) and when.fact.startswith("undefined.")
    elif isinstance(expected, Compare):
        assert isinstance(when, Compare)
        assert (when.fact, when.op) == (expected.fact, expected.op)
        assert same_value(when.value, expected.value)
    else:
        assert when == expected


@pytest.mark.parametrize("probe", ["repeated_and_outro", "nested_parens_19kb"])
def test_existing_parser_security_probe_in_isolated_process(probe):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/audit/test_security_audit.py", "-k", probe],
        cwd=root, capture_output=True, text=True, timeout=6,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
