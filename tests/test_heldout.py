"""Held-out paraphrases: full rules phrased differently from test_translator.py.

Authored by hand from the keyword table after the development suite was frozen.
Round 1 first run: 34/35 (two compiler defects fixed afterwards). Round 2 first run: 20/20.
"""

import json
import unittest

from app.models import All, AnyOf, Compare, Not, Outcome
from app.translator import translate
from tests.test_translator import normal, strict

C, A, O, N = Compare, (lambda *c: All(tuple(c))), (lambda *c: AnyOf(tuple(c))), Not
H, D, AP = "HOLD", "DECLINE", "APPROVE"

CASES = [
    ("Hold it for the analysts as mule activity, and keep checking the rest, when the number of different accounts that "
     "have sent transfers to this payee's account in the 30 minutes before this one, this one included, is 5 or more.",
     C("f.cp_senders_30m", "gte", 5), Outcome(H, "MULE_ACTIVITY"), False),
    ("If this card has been used for at least 3 card payments of no more than 100 Taka each in the 10 minutes before "
     "this one, decline it as card testing, freeze the account, and don't check any further rules.",
     C("f.small_card_10m", "gte", 3), Outcome(D, "CARD_TESTING", True), True),
    ("Decline it as a dormant reactivation when both the customer was last active 365 days ago or more and the amount "
     "is at least 20000 Taka. Keep checking the rest.",
     A(C("event.customer.last_active_days", "gte", 365), C("event.amount", "gte", 20000)),
     Outcome(D, "DORMANT_REACTIVATION"), False),
    ('If any one of these is true: the merchant\'s country is something other than "BD", the card was used online, or '
     "the hour a clock in Dhaka showed is less than 5, hold it for the analysts as card testing and keep checking the rest.",
     O(C("event.merchant.country", "neq", "BD"), C("event.entry_mode", "eq", "ONLINE"), C("txn.hour", "lt", 5)),
     Outcome(H, "CARD_TESTING"), False),
    ('When the method of the customer\'s most recent password reset is "CALL_CENTER" and the customer\'s password was '
     "reset 30 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     A(C("f.last_reset_method", "eq", "CALL_CENTER"), C("f.mins_since_reset", "lte", 30)),
     Outcome(H, "ACCOUNT_TAKEOVER"), False),
    ("Approve it with no fraud reason and don't check any further rules if the bank's analysts have confirmed this "
     "payee as a fraudster.",
     C("counterparty.confirmed_fraud", "eq", True), Outcome(AP, "NONE"), True),
    ('If it is not the case that the customer\'s home city is "Dhaka", approve it with no fraud reason, and keep '
     "checking the rest.",
     N(C("event.customer.home_geo", "eq", "Dhaka")), Outcome(AP, "NONE"), False),
    ("Hold it for the analysts as a social engineering scam if the rail is one of NPSB, BEFTN and the amount is "
     "25000 Taka or more. Keep checking the rest.",
     A(C("event.rail", "in", ["NPSB", "BEFTN"]), C("event.amount", "gte", 25000)),
     Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
    ("Decline it as mule activity when three things all hold: the account has made 3 or more MFS cash-outs in the 10 "
     "minutes before this one, the number of different MFS agents used by this account in the 90 minutes before this "
     "one (this one included) is 3 or more, and the amount is 5000 Taka or more. Don't check any further rules.",
     A(C("f.cashouts_10m", "gte", 3), C("f.agents_90m", "gte", 3), C("event.amount", "gte", 5000)),
     Outcome(D, "MULE_ACTIVITY"), True),
    ("If the largest single MFS cash-out from the same account in the 45 minutes before this one was 25000 Taka or "
     "more, hold it for the analysts as mule activity and keep checking the rest.",
     C("f.cash_max_45m", "gte", 25000), Outcome(H, "MULE_ACTIVITY"), False),
    ('Hold it as social engineering scam if the memo contains any of these, ignoring case: "lottery", "প্রাইজ", '
     '"KYC update", and the payee is new to this customer, and keep checking the rest.',
     A(C("event.memo", "contains_any", ["lottery", "প্রাইজ", "KYC update"]), C("counterparty.is_new", "eq", True)),
     Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
    ("Decline it as an account takeover and freeze the account if fewer than 10 minutes have passed since the "
     "customer's most recent device change and the amount is more than 30000 Taka; don't check any further rules.",
     A(C("f.mins_since_device_change", "lt", 10), C("event.amount", "gt", 30000)),
     Outcome(D, "ACCOUNT_TAKEOVER", True), True),
    ("If the number of logins that failed on this device in the 30 minutes before this one is 5 or more, hold it for "
     "the analysts as an account takeover and keep checking the rest.",
     C("f.dev_fail_30m", "gte", 5), Outcome(H, "ACCOUNT_TAKEOVER"), False),
    ("If the customer logged in successfully 5 minutes ago or less, approve it with no fraud reason and keep checking "
     "the rest.",
     C("f.mins_since_login", "lte", 5), Outcome(AP, "NONE"), False),
    ("Hold it for the analysts as mule activity when the total amount of the customer's transfers and logins in the "
     "60 minutes before this one is 200000 Taka or more, and keep checking the rest.",
     C("f.cust_amt_60m", "gte", 200000), Outcome(H, "MULE_ACTIVITY"), False),
    ("If the number of earlier transfers or MFS cash-outs of 10000 Taka or more from the same device in the 60 minutes "
     "before this one is 2 or more, decline it as mule activity and keep checking the rest.",
     C("f.dev_big_60m", "gte", 2), Outcome(D, "MULE_ACTIVITY"), False),
    ("If whether the event was made at the customer's home is false, hold it as an account takeover and keep checking "
     "the rest.",
     C("txn.geo_is_home", "eq", False), Outcome(H, "ACCOUNT_TAKEOVER"), False),
    ('If the customer\'s segment is not equal to "GENERAL", approve it with no fraud reason and keep checking the rest.',
     C("event.customer.segment", "neq", "GENERAL"), Outcome(AP, "NONE"), False),
    ("If the customer is in the 18-25 age band, hold it as a social engineering scam and keep checking the rest.",
     C("event.customer.age_band", "eq", "18-25"), Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
    ('If the account\'s latest earlier transfer had the memo "rent", approve it with no fraud reason and keep checking '
     "the rest.",
     C("f.last_memo", "eq", "rent"), Outcome(AP, "NONE"), False),
    ("If this customer first paid the payee 30 days ago or more, approve it with no fraud reason and don't check any "
     "further rules.",
     C("counterparty.first_seen_days", "gte", 30), Outcome(AP, "NONE"), True),
    ("If what the customer could still spend from this account just before this event is less than the number 0, "
     "decline it with no fraud reason and keep checking the rest.",
     C("account.balance", "lt", 0), Outcome(D, "NONE"), False),
    ('If the event\'s type is "TRANSFER", hold it as mule activity and keep checking the rest.',
     C("event.type", "eq", "TRANSFER"), Outcome(H, "MULE_ACTIVITY"), False),
    ("If the card payment was made at a point of sale, approve it with no fraud reason and keep checking the rest.",
     C("event.entry_mode", "eq", "POS"), Outcome(AP, "NONE"), False),
    ("Hold it for the analysts as a dormant reactivation if it is not the case that all of these: the customer is in "
     "the business segment, the amount is 1000 Taka or less, and the payee's bank is \"Pubali Bank\". Keep checking "
     "the rest.",
     N(A(C("event.customer.segment", "eq", "BUSINESS"), C("event.amount", "lte", 1000),
         C("event.counterparty.bank", "eq", "Pubali Bank"))),
     Outcome(H, "DORMANT_REACTIVATION"), False),
    ("If 3 or more different customers logged in or sent transfers from the same device in the 60 minutes before this "
     "one, decline it as an account takeover and keep checking the rest.",
     C("f.dev_people_60m", "gte", 3), Outcome(D, "ACCOUNT_TAKEOVER"), False),
    ("Decline it as card testing when the largest card payment made with the same card in the 30 minutes before this "
     "one is 50 Taka or less and the card has made 4 or more card payments in the 5 minutes before this one. Don't "
     "check any further rules.",
     A(C("f.card_max_30m", "lte", 50), C("f.card_cnt_5m", "gte", 4)), Outcome(D, "CARD_TESTING"), True),
    ("If the total sent by this account in transfers to payees it had never paid before during the 90 minutes before "
     "this one is 70000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
     C("f.out_new_sum_90m", "gte", 70000), Outcome(H, "MULE_ACTIVITY"), False),
    ("If the amount is 300 or more percent of the customer's average monthly outgoing amount, hold it as a social "
     "engineering scam and keep checking the rest.",
     C("txn.amount_pct_of_monthly_avg", "gte", 300), Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
    ("If the customer's credit score is less than 400, decline it as mule activity and keep checking the rest.",
     C("undefined", "lt", 400), Outcome(D, "MULE_ACTIVITY"), False),
    ("If the account made 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in "
     "the 40 minutes before this one, hold it as mule activity and keep checking the rest.",
     C("undefined", "gte", 2), Outcome(H, "MULE_ACTIVITY"), False),
    ("If the customer added this payee as a beneficiary less than 15 minutes before this transfer, hold it for the "
     "analysts as a social engineering scam and keep checking the rest.",
     C("counterparty.mins_since_beneficiary_add", "lt", 15), Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
    ("If the number of different devices the customer logged in from in the 60 minutes before this one is 4 or more, "
     "hold it as an account takeover and keep checking the rest.",
     C("f.devices_60m", "gte", 4), Outcome(H, "ACCOUNT_TAKEOVER"), False),
    ("If the minutes since the account's latest outgoing payment (a transfer, MFS cash-out, card payment or bill "
     "payment) are 1 or less, hold it as mule activity and keep checking the rest.",
     C("f.mins_since_out", "lte", 1), Outcome(H, "MULE_ACTIVITY"), False),
    ("Decline it as an account takeover if either the customer's latest failed login was 5 minutes ago or less or "
     "the new device of the customer's latest device change is something other than \"D-1\", and keep checking the rest.",
     O(C("f.mins_since_fail", "lte", 5), C("f.new_device", "neq", "D-1")), Outcome(D, "ACCOUNT_TAKEOVER"), False),
]

# Round 2 (structure-focused), authored after round 1 fixes; first run 20/20.
CASES += [
 ("When the hour a clock in Dhaka showed is one of 0, 1, 2, 3, decline it as an account takeover. Freeze the account. Don't check any further rules.",
  C("txn.hour", "in", [0, 1, 2, 3]), Outcome(D, "ACCOUNT_TAKEOVER", True), True),
 ("If the amount is not equal to 5000, hold it as mule activity and keep checking the rest.",
  C("event.amount", "neq", 5000), Outcome(H, "MULE_ACTIVITY"), False),
 ("If whether the payee is new is false, approve it with no fraud reason and don't check any further rules.",
  C("counterparty.is_new", "eq", False), Outcome(AP, "NONE"), True),
 ("If the minutes since the customer's latest SIM swap are missing or null, approve it with no fraud reason and keep checking the rest.",
  C("f.mins_since_sim_swap", "is_missing", None), Outcome(AP, "NONE"), False),
 ("Hold it for the analysts as an account takeover if any one of these holds: the customer's latest password reset was 20 minutes ago or less, "
  "the customer's latest device change was 20 minutes ago or less, or the customer's SIM was swapped 20 minutes ago or less. Keep checking the rest.",
  O(C("f.mins_since_reset", "lte", 20), C("f.mins_since_device_change", "lte", 20), C("f.mins_since_sim_swap", "lte", 20)),
  Outcome(H, "ACCOUNT_TAKEOVER"), False),
 ("If both the customer is a student and either the amount is 20000 Taka or more or it is not the case that the transfer was made in the customer's home city, "
  "hold it as a social engineering scam and keep checking the rest.",
  A(C("event.customer.segment", "eq", "STUDENT"), O(C("event.amount", "gte", 20000), N(C("txn.geo_is_home", "eq", True)))),
  Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
 ("Decline it as card testing and keep checking the rest if the card has made 10 or more card payments in the 30 minutes before this one.",
  C("f.card_30m", "gte", 10), Outcome(D, "CARD_TESTING"), False),
 ("If the merchant's category contains any of these, ignoring case: \"bet\", \"casino\", and the card was used online, decline it as card testing, and keep checking the rest.",
  A(C("event.merchant.category", "contains_any", ["bet", "casino"]), C("event.entry_mode", "eq", "ONLINE")), Outcome(D, "CARD_TESTING"), False),
 ("If the customer's account is 7 days old or less, hold it as mule activity and keep checking the rest.",
  C("event.customer.account_age_days", "lte", 7), Outcome(H, "MULE_ACTIVITY"), False),
 ("If the MFS agent is one of \"AG-1\", \"AG-2\" and the customer's latest earlier MFS cash-out or transfer had the memo \"cash\", decline it as mule activity and keep checking the rest.",
  A(C("event.agent_id", "in", ["AG-1", "AG-2"]), C("f.last_out_memo", "eq", "cash")), Outcome(D, "MULE_ACTIVITY"), False),
 ("If the payee's bank is \"Dutch-Bangla Bank\" and the payee's name contains any of these, ignoring case: \"traders\", hold it for the analysts as mule activity, and keep checking the rest.",
  A(C("event.counterparty.bank", "eq", "Dutch-Bangla Bank"), C("event.counterparty.name", "contains_any", ["traders"])), Outcome(H, "MULE_ACTIVITY"), False),
 ("If it is not the case that any one of these: the rail is RTGS, the rail is BEFTN, or the amount is 1000000 Taka or more, approve it with no fraud reason and keep checking the rest.",
  N(O(C("event.rail", "eq", "RTGS"), C("event.rail", "eq", "BEFTN"), C("event.amount", "gte", 1000000))), Outcome(AP, "NONE"), False),
 ("If the customer's customer ID is \"C-9\", decline it with no fraud reason and freeze the account, and keep checking the rest.",
  C("event.customer.id", "eq", "C-9"), Outcome(D, "NONE", True), False),
 ("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, not counting this one, is 2 or more and the payee is new, hold it as mule activity and keep checking the rest.",
  A(C("f.payers_60m", "gte", 2), C("counterparty.is_new", "eq", True)), Outcome(H, "MULE_ACTIVITY"), False),
 ("If the customer's last active days is 90 or more and the customer is aged 60 or older, hold it as a dormant reactivation and keep checking the rest.",
  A(C("event.customer.last_active_days", "gte", 90), C("event.customer.age_band", "eq", "60+")), Outcome(H, "DORMANT_REACTIVATION"), False),
 ("Decline it as an account takeover, freeze the account and don't check any further rules when the password reset method is \"CALL_CENTER\".",
  C("event.method", "eq", "CALL_CENTER"), Outcome(D, "ACCOUNT_TAKEOVER", True), True),
 ("If the largest transfer from the same account in the 60 minutes before this one is missing or null and the amount is 40000 Taka or more, hold it as a dormant reactivation and keep checking the rest.",
  A(C("f.tr_max_60m", "is_missing", None), C("event.amount", "gte", 40000)), Outcome(H, "DORMANT_REACTIVATION"), False),
 ("If the total of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 15 minutes before this one is 30000 Taka or more, hold it as mule activity and keep checking the rest.",
  C("f.out_sum_15m", "gte", 30000), Outcome(H, "MULE_ACTIVITY"), False),
 ("If the verdict is something other than LEGIT, approve it with no fraud reason and keep checking the rest.",
  C("event.verdict", "neq", "LEGIT"), Outcome(AP, "NONE"), False),
 ("If the customer's age band is one of \"46-59\", \"60+\", hold it as a social engineering scam and keep checking the rest.",
  C("event.customer.age_band", "in", ["46-59", "60+"]), Outcome(H, "SOCIAL_ENGINEERING_SCAM"), False),
]

class HeldOut(unittest.TestCase):
    def test_heldout(self):
        failures = []
        for text, expected, outcome, stop in CASES:
            try:
                when, then, halt = translate(text)
                ok = strict(normal(when)) == strict(normal(expected)) and (then, halt) == (outcome, stop)
                got = (normal(when), then, halt)
            except Exception as exc:  # noqa: BLE001 - record any failure
                ok, got = False, repr(exc)
            if not ok:
                failures.append((text[:90], got))
        print(f"\nheld-out: {len(CASES) - len(failures)}/{len(CASES)}")
        for failure in failures:
            print(json.dumps(failure, ensure_ascii=False, default=repr))
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
