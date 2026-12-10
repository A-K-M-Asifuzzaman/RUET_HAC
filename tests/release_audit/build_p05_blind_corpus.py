"""Fresh blind generalization corpus builder for P05 final release verification.

Authored strictly from Night_Watch_Problem_Statement.pdf and
Night_Watch_Rule_Language.pdf BEFORE inspecting the P04 translator changes,
docs/P04_REPAIR.md, or tests/test_p04_repairs.py.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def leaf(fact: str, op: str, value=None) -> dict:
    return {"fact": fact, "op": op, "value": value}


def all_of(*children: dict) -> dict:
    return {"all": list(children)}


def any_of(*children: dict) -> dict:
    return {"any": list(children)}


def not_of(child: dict) -> dict:
    return {"not": child}


def out(decision: str, reason: str, freeze: bool = False) -> dict:
    return {"decision": decision, "reason": reason, "freeze": freeze}


def case(cid: str, section: str, text: str, when: dict, then: dict, stop: bool, notes: str = "") -> dict:
    return {
        "id": cid,
        "section": section,
        "text": text,
        "expected": {"when": when, "then": then, "stop": stop},
        "notes": notes,
    }


CASES: list[dict] = [
    # =========================================================================
    # A. COMPLEX HISTORICAL FEATURES (24 cases)
    # =========================================================================
    case(
        "A-01", "A_features",
        "If the combined Taka of earlier transfers from the same account to payees the customer had never paid before in the 90 minutes before this event is 85000 Taka or more, decline it as a social engineering scam, and don't check any further rules.",
        leaf("f.out_new_sum_90m", "gte", 85000),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM"), True,
    ),
    case(
        "A-02", "A_features",
        "Hold it for the analysts as mule activity when the sum of earlier transfers of the same account whose payee first-seen date is missing or null in the 90 minutes before this event is more than 35000 Taka. Keep checking the rest.",
        leaf("f.out_new_sum_90m", "gt", 35000),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "A-03", "A_features",
        "If the combined amount of earlier transfers or logins of the same customer in the 60 minutes before this event is more than 95000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.cust_amt_60m", "gt", 95000),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "A-04", "A_features",
        "Decline it as an account takeover when 4 or more separate customers appear in earlier logins or transfers on the same device in the 60 minutes before this event, and don't check any further rules.",
        leaf("f.dev_people_60m", "gte", 4),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "A-05", "A_features",
        "If the same device made no more than 2 earlier transfers or MFS cash-outs worth at least 10000 Taka in the 60 minutes before this event, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.dev_big_60m", "lte", 2),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "A-06", "A_features",
        "If the same device has 4 or more earlier transfers or MFS cash-outs whose amount is 10000 Taka or more in the 60 minutes before this event, decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("f.dev_big_60m", "gte", 4),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "A-07", "A_features",
        "If the same card had fewer than 3 earlier card payments of no more than 100 Taka in the 10 minutes before this event, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.small_card_10m", "lt", 3),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "A-08", "A_features",
        "If the same card has 6 or more earlier card payments whose amount is at most 100 Taka in the 10 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("f.small_card_10m", "gte", 6),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "A-09", "A_features",
        "If 4 or more unique MFS agents appear among MFS cash-outs of the same account in the 90 minutes before this event, counting this event as well, decline it as mule activity, and don't check any further rules.",
        leaf("f.agents_90m", "gte", 4),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "A-10", "A_features",
        "If 5 or more different sending accounts made transfers to the same payee account in the 15 minutes before this event, including this transfer, decline it as mule activity, freeze the account, and don't check any further rules.",
        leaf("f.senders_15m", "gte", 5),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "A-11", "A_features",
        "If 3 or more distinct accounts sent earlier transfers to the same payee account in the 60 minutes before this event, excluding the current event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.payers_60m", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "A-12", "A_features",
        "If 3 or more distinct accounts sent transfers to the same payee account in the 60 minutes before this event, including the current event, decline it as mule activity, and don't check any further rules.",
        leaf("f.senders_to_cp_60m", "gte", 3),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "A-13", "A_features",
        "If the combined amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event, counting this one too, is more than 110000 Taka, decline it as a dormant reactivation, and don't check any further rules.",
        leaf("f.out_sum_30m_inc", "gt", 110000),
        out("DECLINE", "DORMANT_REACTIVATION"), True,
    ),
    case(
        "A-14", "A_features",
        "If the combined amount of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event, not counting this one, is 110000 Taka or more, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        leaf("f.out_sum_30m", "gte", 110000),
        out("HOLD", "DORMANT_REACTIVATION"), False,
    ),
    case(
        "A-15", "A_features",
        "If the same device had 2 or more earlier transfers or MFS cash-outs of at least 50000 Taka in the 60 minutes before this event, decline it as mule activity, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 2),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Unsupported filter 50000 (only >= 10000 exists in f.dev_big_60m)",
    ),
    case(
        "A-16", "A_features",
        "If the same card had 3 or more earlier card payments of 500 Taka or less in the 10 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 3),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Unsupported filter 500 (only <= 100 exists in f.small_card_10m)",
    ),
    case(
        "A-17", "A_features",
        "If the same card had 4 or more earlier card payments in the 45 minutes before this event, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 4),
        out("HOLD", "CARD_TESTING"), False,
        notes="Unsupported window 45m for card count",
    ),
    case(
        "A-18", "A_features",
        "If the largest amount among earlier card payments of the same card in the 120 minutes before this event, excluding this event, is 25000 Taka or more, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 25000),
        out("HOLD", "CARD_TESTING"), False,
        notes="f.card_max_120m is inclusive-only; exclusive 120m does not exist",
    ),
    case(
        "A-19", "A_features",
        "If the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 15 minutes before this event, including this event, is 30000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 30000),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="f.out_sum_15m is exclusive-only; inclusive 15m does not exist",
    ),
    case(
        "A-20", "A_features",
        "If the same device had 2 or more earlier bill payments in the 20 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 2),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Unsupported group key device for bill payments (only account exists)",
    ),
    case(
        "A-21", "A_features",
        "If the memo of the account's latest earlier transfer or MFS cash-out is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.last_out_memo", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "A-22", "A_features",
        "If the memo of the account's latest earlier transfer is not equal to \"rent\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("f.last_memo", "neq", "rent"),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "A-23", "A_features",
        "If the new device from the customer's latest earlier device change is one of \"D-z1\", \"D-z2\", decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("f.new_device", "in", ["D-z1", "D-z2"]),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "A-24", "A_features",
        "If the method of the customer's latest earlier password reset is none of these: \"SMS_OTP\", \"BIOMETRIC\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.last_reset_method", "not_in", ["SMS_OTP", "BIOMETRIC"]),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),

    # =========================================================================
    # B. NESTED LOGICAL CONDITIONS (16 cases)
    # =========================================================================
    case(
        "B-01", "B_nesting",
        "If both the customer's account age is 10 days or less and either the amount is 40000 Taka or more or the transfer is sent by RTGS, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("event.customer.account_age_days", "lte", 10),
            any_of(
                leaf("event.amount", "gte", 40000),
                leaf("event.rail", "eq", "RTGS"),
            ),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "B-02", "B_nesting",
        "If either both the card was used online and the merchant's country is none of these: \"BD\" or both the amount is 15000 Taka or more and the same card has 3 or more earlier card payments in the 10 minutes before this event, hold it for the analysts as card testing, and keep checking the rest.",
        any_of(
            all_of(
                leaf("event.entry_mode", "eq", "ONLINE"),
                leaf("event.merchant.country", "not_in", ["BD"]),
            ),
            all_of(
                leaf("event.amount", "gte", 15000),
                leaf("f.card_count_10m", "gte", 3),
            ),
        ),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "B-03", "B_nesting",
        "If it is not the case that three things come together: the customer belongs to the salaried segment, the event was made from the customer's home city, and the amount is 15000 Taka or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        not_of(all_of(
            leaf("event.customer.segment", "eq", "SALARIED"),
            leaf("txn.geo_is_home", "eq", True),
            leaf("event.amount", "lte", 15000),
        )),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Not over counted list of 3 things",
    ),
    case(
        "B-04", "B_nesting",
        "If it is not the case that any one of these two things holds: the transfer is sent by INTERNAL, or the customer's account was opened 365 days ago or more, hold it for the analysts as mule activity, and keep checking the rest.",
        not_of(any_of(
            leaf("event.rail", "eq", "INTERNAL"),
            leaf("event.customer.account_age_days", "gte", 365),
        )),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Not over counted any-of-2 list",
    ),
    case(
        "B-05", "B_nesting",
        "If it is not the case that either both the customer is salaried and the amount is less than 5000 Taka or the transfer is sent by INTERNAL, hold it for the analysts as mule activity, and keep checking the rest.",
        not_of(any_of(
            all_of(
                leaf("event.customer.segment", "eq", "SALARIED"),
                leaf("event.amount", "lt", 5000),
            ),
            leaf("event.rail", "eq", "INTERNAL"),
        )),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Not over nested either(both(...), ...)",
    ),
    case(
        "B-06", "B_nesting",
        "If all of these are met: the amount is 20000 Taka or more, and any one of these holds: both the customer is elderly and it is not the case that either the transfer is sent by INTERNAL or the event was made from the customer's usual city, or the payee is a confirmed fraudster, decline it as a social engineering scam, and don't check any further rules.",
        all_of(
            leaf("event.amount", "gte", 20000),
            any_of(
                all_of(
                    leaf("event.customer.segment", "eq", "ELDERLY"),
                    not_of(any_of(
                        leaf("event.rail", "eq", "INTERNAL"),
                        leaf("txn.geo_is_home", "eq", True),
                    )),
                ),
                leaf("counterparty.confirmed_fraud", "eq", True),
            ),
        ),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM"), True,
        notes="Depth 5 nesting: All -> Any -> All -> Not -> Any -> Leaf",
    ),
    case(
        "B-07", "B_nesting",
        "If it is not the case that all of these are true: the customer's account age is 180 days or more, and either both the event was made from the customer's home city and the amount is 5000 Taka or less or the biller category is \"ELECTRICITY\", hold it for the analysts as an account takeover, and keep checking the rest.",
        not_of(all_of(
            leaf("event.customer.account_age_days", "gte", 180),
            any_of(
                all_of(
                    leaf("txn.geo_is_home", "eq", True),
                    leaf("event.amount", "lte", 5000),
                ),
                leaf("event.biller_category", "eq", "ELECTRICITY"),
            ),
        )),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Depth 4: Not -> All -> Any -> All -> Leaf",
    ),
    case(
        "B-08", "B_nesting",
        "If both the amount is 1000 Taka or more and all of an empty list of conditions are met, which is always true, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("event.amount", "gte", 1000),
            all_of(),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Empty all nested inside both/and",
    ),
    case(
        "B-09", "B_nesting",
        "If either the amount is 90000 Taka or more or any one of an empty list of conditions is met, which is never true, decline it as mule activity, and don't check any further rules.",
        any_of(
            leaf("event.amount", "gte", 90000),
            any_of(),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Empty any nested inside either/or",
    ),
    case(
        "B-10", "B_nesting",
        "If it is not the case that all of an empty list of conditions are met, which is always true, decline it as card testing, and don't check any further rules.",
        not_of(all_of()),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Not over empty all",
    ),
    case(
        "B-11", "B_nesting",
        "If all of these hold: the amount is 30000 Taka or more, the customer is aged 60 or more, and either the payee is new or the memo contains any of these, ignoring case: \"prize\", \"tax\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        all_of(
            leaf("event.amount", "gte", 30000),
            leaf("event.customer.age_band", "eq", "60+"),
            any_of(
                leaf("counterparty.is_new", "eq", True),
                leaf("event.memo", "contains_any", ["prize", "tax"]),
            ),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="all of these: A, B, and either C or D",
    ),
    case(
        "B-12", "B_nesting",
        "If any one of these holds: the customer's SIM was swapped 20 minutes ago or less, both the customer changed their device 30 minutes ago or less and the amount is 15000 Taka or more, or the bank's analysts have confirmed this payee as a fraudster, decline it as an account takeover, freeze the account, and don't check any further rules.",
        any_of(
            leaf("f.mins_since_sim_swap", "lte", 20),
            all_of(
                leaf("f.mins_since_device_change", "lte", 30),
                leaf("event.amount", "gte", 15000),
            ),
            leaf("counterparty.confirmed_fraud", "eq", True),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
        notes="any one of these: A, both B and C, or D",
    ),
    case(
        "B-13", "B_nesting",
        "If both either the transfer is sent by RTGS or the transfer is sent by NPSB and either the amount is 50000 Taka or more or the payee is new, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            any_of(
                leaf("event.rail", "eq", "RTGS"),
                leaf("event.rail", "eq", "NPSB"),
            ),
            any_of(
                leaf("event.amount", "gte", 50000),
                leaf("counterparty.is_new", "eq", True),
            ),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="All of two nested Any groups (both either A or B and either C or D)",
    ),
    case(
        "B-14", "B_nesting",
        "If the customer was last active 150 days ago or more before tonight, and both the amount is 200 percent or more of the customer's average monthly outgoing amount and it is not the case that the event was made from the customer's home city, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
        all_of(
            leaf("event.customer.last_active_days", "gte", 150),
            all_of(
                leaf("txn.amount_pct_of_monthly_avg", "gte", 200),
                not_of(leaf("txn.geo_is_home", "eq", True)),
            ),
        ),
        out("DECLINE", "DORMANT_REACTIVATION", True), True,
    ),
    case(
        "B-15", "B_nesting",
        "Decline it as an account takeover when all of these are met: the customer failed to log in 3 or more times in the 45 minutes before this event, it is not the case that the customer's latest successful login was 15 minutes ago or less, and either the customer's SIM was swapped 60 minutes ago or less or their password was reset 60 minutes ago or less. Don't check any further rules.",
        all_of(
            leaf("f.failed_logins_45m", "gte", 3),
            not_of(leaf("f.mins_since_login", "lte", 15)),
            any_of(
                leaf("f.mins_since_sim_swap", "lte", 60),
                leaf("f.mins_since_reset", "lte", 60),
            ),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "B-16", "B_nesting",
        "If either the customer's available balance just before this event is less than 500 Taka or both the Dhaka hour when the event happened is 2 or less and the amount is 75000 Taka or more, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        any_of(
            leaf("account.balance", "lt", 500),
            all_of(
                leaf("txn.hour", "lte", 2),
                leaf("event.amount", "gte", 75000),
            ),
        ),
        out("HOLD", "DORMANT_REACTIVATION"), False,
    ),

    # =========================================================================
    # C. TYPE AND VALUE HANDLING (18 cases)
    # =========================================================================
    case(
        "C-01", "C_types_values",
        "If the same card has had 0 earlier card payments in the 5 minutes before this event, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.card_cnt_5m", "eq", 0),
        out("APPROVE", "NONE"), False,
        notes="Exact count 0 without comparison phrase",
    ),
    case(
        "C-02", "C_types_values",
        "If the customer had 3 failed logins in the 30 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.failed_logins_30m", "eq", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Exact count 3 without comparison phrase",
    ),
    case(
        "C-03", "C_types_values",
        "If the account has made 2 bill payments in the 20 minutes before this one, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.bills_20m", "eq", 2),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "C-04", "C_types_values",
        "If the amount equals 7500 Taka, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.amount", "eq", 7500),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "C-05", "C_types_values",
        "If the amount is not equal to 500 Taka, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.amount", "neq", 500),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "C-06", "C_types_values",
        "If the customer's account age is equal to 90 days, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.account_age_days", "eq", 90),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "C-07", "C_types_values",
        "If the amount is one of 500 Taka, 1000 Taka, 2500 Taka, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.amount", "in", [500, 1000, 2500]),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "C-08", "C_types_values",
        "If the amount is none of these: 100 Taka, 200 Taka, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.amount", "not_in", [100, 200]),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "C-09", "C_types_values",
        "If the amount is not equal to the string \"1000\", decline it as mule activity, and don't check any further rules.",
        leaf("event.amount", "neq", "1000"),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Explicit type mismatch with neq",
    ),
    case(
        "C-10", "C_types_values",
        "If whether the bank's analysts have confirmed this payee as a fraudster equals the number 1, decline it as mule activity, and don't check any further rules.",
        leaf("counterparty.confirmed_fraud", "eq", 1),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Explicit bool vs int mismatch",
    ),
    case(
        "C-11", "C_types_values",
        "If the customer's available balance just before this event is less than -100 Taka, decline it as mule activity, and don't check any further rules.",
        leaf("account.balance", "lt", -100),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Negative integer threshold",
    ),
    case(
        "C-12", "C_types_values",
        "If the amount is 4294967296 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules.",
        leaf("event.amount", "gte", 4294967296),
        out("DECLINE", "MULE_ACTIVITY", True), True,
        notes="2^32 large integer beyond 32-bit signed/unsigned boundary",
    ),
    case(
        "C-13", "C_types_values",
        "If the event is one of a transfer, a card payment, or a bill payment, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.type", "in", ["TRANSFER", "CARD_TXN", "BILL_PAY"]),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "C-14", "C_types_values",
        "If the event is none of these: a salary credit, an incoming remittance, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.type", "not_in", ["SALARY_CREDIT", "REMITTANCE_IN"]),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "C-15", "C_types_values",
        "If the event is either an MFS cash-out or a bill payment, hold it for the analysts as mule activity, and keep checking the rest.",
        any_of(
            leaf("event.type", "eq", "MFS_CASHOUT"),
            leaf("event.type", "eq", "BILL_PAY"),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Semantically equivalent to event.type in ['MFS_CASHOUT', 'BILL_PAY']",
    ),
    case(
        "C-16", "C_types_values",
        "If the memo is one of \"ABC\", the number 42, false, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "in", ["ABC", 42, False]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Mixed-type list",
    ),
    case(
        "C-17", "C_types_values",
        "If the payee's bank is one of an empty list of values, which is never true, decline it as mule activity, and don't check any further rules.",
        leaf("event.counterparty.bank", "in", []),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "C-18", "C_types_values",
        "If the memo is \"  বিকাশ ক্যাশ আউট  \", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "eq", "  বিকাশ ক্যাশ আউট  "),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Bangla literal with exact leading and trailing spaces",
    ),

    # =========================================================================
    # D. SEMANTIC GROUNDING (16 cases)
    # =========================================================================
    case(
        "D-01", "D_grounding",
        "If the memo is \"gift\", and the memo of the account's latest earlier transfer is \"refund\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        all_of(
            leaf("event.memo", "eq", "gift"),
            leaf("f.last_memo", "eq", "refund"),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Current event.memo vs historical f.last_memo",
    ),
    case(
        "D-02", "D_grounding",
        "If the device used is \"D-9\", and the new device from the customer's latest earlier device change is \"D-9\", hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("event.device_id", "eq", "D-9"),
            leaf("f.new_device", "eq", "D-9"),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Current event.device_id vs historical f.new_device",
    ),
    case(
        "D-03", "D_grounding",
        "If the amount is 40000 Taka or more, and the largest amount among earlier transfers of the same account in the 60 minutes before this event is 10000 Taka or less, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        all_of(
            leaf("event.amount", "gte", 40000),
            leaf("f.tr_max_60m", "lte", 10000),
        ),
        out("HOLD", "DORMANT_REACTIVATION"), False,
        notes="Current event.amount vs historical f.tr_max_60m",
    ),
    case(
        "D-04", "D_grounding",
        "If the customer is \"C-881\", and the customer's own account is \"A-881\", approve it with no fraud reason, and keep checking the rest.",
        all_of(
            leaf("event.customer.id", "eq", "C-881"),
            leaf("event.account_id", "eq", "A-881"),
        ),
        out("APPROVE", "NONE"), False,
        notes="event.customer.id vs event.account_id",
    ),
    case(
        "D-05", "D_grounding",
        "If the customer's usual district is \"Khulna\", and the event was made in \"Dhaka\", hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("event.customer.home_geo", "eq", "Khulna"),
            leaf("event.geo", "eq", "Dhaka"),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="event.customer.home_geo ('usual district') vs event.geo",
    ),
    case(
        "D-06", "D_grounding",
        "If the event wasn't made from the customer's usual city, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.geo_is_home", "eq", False),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Contraction 'wasn't made from' + 'usual city'",
    ),
    case(
        "D-07", "D_grounding",
        "If the event was made from the customer's usual district, approve it with no fraud reason, and keep checking the rest.",
        leaf("txn.geo_is_home", "eq", True),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "D-08", "D_grounding",
        "If the merchant's risk score is 90 or more, decline it as card testing, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 90),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Unknown merchant attribute must stay undefined",
    ),
    case(
        "D-09", "D_grounding",
        "If the customer's trust level is less than 3, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "lt", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Unknown customer attribute must stay undefined",
    ),
    case(
        "D-10", "D_grounding",
        "If the account's daily limit is less than 50000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "lt", 50000),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Unknown account attribute must stay undefined",
    ),
    case(
        "D-11", "D_grounding",
        "If the card's fraud score is more than 75, decline it as card testing, and don't check any further rules.",
        leaf("__UNDEFINED__", "gt", 75),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Unknown card attribute must stay undefined",
    ),
    case(
        "D-12", "D_grounding",
        "If the payee's risk rating is 8 or more, decline it as mule activity, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 8),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Unknown payee attribute must stay undefined",
    ),
    case(
        "D-13", "D_grounding",
        "If the minutes since the customer's latest SIM swap is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.mins_since_sim_swap", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "D-14", "D_grounding",
        "If the minutes since this customer last added this payee as a beneficiary is missing or null, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("counterparty.mins_since_beneficiary_add", "is_missing", None),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "D-15", "D_grounding",
        "If the minutes since the customer's latest password reset is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.mins_since_reset", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "D-16", "D_grounding",
        "If the payee's first-seen date is \"2025-11-15\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.counterparty.first_seen", "eq", "2025-11-15"),
        out("APPROVE", "NONE"), False,
    ),

    # =========================================================================
    # E. OUTCOME EXTRACTION & MULTI-SENTENCE / QUOTED DECOYS (16 cases)
    # =========================================================================
    case(
        "E-01", "E_outcomes",
        "Approve it with no fraud reason if the amount is 200 Taka or less. Keep checking the rest.",
        leaf("event.amount", "lte", 200),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "E-02", "E_outcomes",
        "Hold it for the analysts as a dormant reactivation when the customer has been inactive for 200 days or more before tonight. Don't check any further rules.",
        leaf("event.customer.last_active_days", "gte", 200),
        out("HOLD", "DORMANT_REACTIVATION"), True,
    ),
    case(
        "E-03", "E_outcomes",
        "Decline it as card testing. Freeze the account. Don't check any further rules. This applies when the same card has 5 or more earlier card payments in the 5 minutes before this event.",
        leaf("f.card_cnt_5m", "gte", 5),
        out("DECLINE", "CARD_TESTING", True), True,
        notes="Outcome, freeze, stop, and condition split across 4 sentences",
    ),
    case(
        "E-04", "E_outcomes",
        "If the amount is 60000 Taka or more and the payee is new, then decline it as a social engineering scam. Freeze the account. Keep checking the rest.",
        all_of(
            leaf("event.amount", "gte", 60000),
            leaf("counterparty.is_new", "eq", True),
        ),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM", True), False,
        notes="Freeze and continue in separate trailing sentences",
    ),
    case(
        "E-05", "E_outcomes",
        "If the customer's segment is elderly and the transfer is sent by RTGS, decline it as a social engineering scam, and don't check any further rules.",
        all_of(
            leaf("event.customer.segment", "eq", "ELDERLY"),
            leaf("event.rail", "eq", "RTGS"),
        ),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM", False), True,
    ),
    case(
        "E-06", "E_outcomes",
        "If the memo is \"hold it for the analysts as card testing and keep checking the rest\", decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("event.memo", "eq", "hold it for the analysts as card testing and keep checking the rest"),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "E-07", "E_outcomes",
        "Approve it with no fraud reason when the payee's name is \"decline it as mule activity and freeze the account\", and don't check any further rules.",
        leaf("event.counterparty.name", "eq", "decline it as mule activity and freeze the account"),
        out("APPROVE", "NONE", False), True,
    ),
    case(
        "E-08", "E_outcomes",
        "If the memo contains any of these, ignoring case: \"don't check any further rules\", \"freeze the account\", \"approve it with no fraud reason\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "contains_any", ["don't check any further rules", "freeze the account", "approve it with no fraud reason"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM", False), False,
    ),
    case(
        "E-09", "E_outcomes",
        "Decline it as mule activity and freeze the account if the account made 10 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this event; don't check any further rules.",
        leaf("f.out_cnt_60m", "gte", 10),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "E-10", "E_outcomes",
        "If the customer logged in from 4 or more different devices in the 60 minutes before this event, hold it for the analysts as an account takeover. Keep checking the rest.",
        leaf("f.devices_60m", "gte", 4),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "E-11", "E_outcomes",
        "Decline it with no fraud reason if the merchant's category is \"SANCTIONED\". Don't check any further rules.",
        leaf("event.merchant.category", "eq", "SANCTIONED"),
        out("DECLINE", "NONE", False), True,
    ),
    case(
        "E-12", "E_outcomes",
        "Hold it with no fraud reason when the amount is 300000 Taka or more, and keep checking the rest.",
        leaf("event.amount", "gte", 300000),
        out("HOLD", "NONE"), False,
    ),
    case(
        "E-13", "E_outcomes",
        "If the customer's latest failed login was 5 minutes ago or less, and the same device had 3 or more failed logins in the 30 minutes before this event, decline it as an account takeover, freeze the account, and don't check any further rules.",
        all_of(
            leaf("f.mins_since_fail", "lte", 5),
            leaf("f.dev_fail_30m", "gte", 3),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "E-14", "E_outcomes",
        "When the largest amount among earlier MFS cash-outs of the same account in the 45 minutes before this event is 20000 Taka or more, and the same customer made 2 or more earlier MFS cash-outs in the 60 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("f.cash_max_45m", "gte", 20000),
            leaf("f.cash_count_60m", "gte", 2),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "E-15", "E_outcomes",
        "If the payee was added as a beneficiary 5 minutes ago or less, and it is a transfer to a payee this customer has never paid before, decline it as an account takeover, freeze the account, and don't check any further rules.",
        all_of(
            leaf("counterparty.mins_since_beneficiary_add", "lte", 5),
            leaf("counterparty.is_new", "eq", True),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "E-16", "E_outcomes",
        "If the account's latest earlier outgoing payment (transfer, MFS cash-out, card payment or bill payment) was 3 minutes ago or less, and the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 90 minutes before this event is 150000 Taka or more, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
        all_of(
            leaf("f.mins_since_out", "lte", 3),
            leaf("f.out_sum_90m", "gte", 150000),
        ),
        out("DECLINE", "DORMANT_REACTIVATION", True), True,
    ),
]


def main() -> None:
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)), "Duplicate case IDs"
    out_path = Path(__file__).parent / "frozen_p05_blind_cases.json"
    payload = {
        "schema_version": "1.0",
        "phase": "P05",
        "authored_before_p04_inspection": True,
        "total_cases": len(CASES),
        "cases": CASES,
    }
    raw = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    out_path.write_text(raw, encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    print(f"Wrote {out_path} ({len(CASES)} cases)")
    print(f"SHA-256: {digest}")


if __name__ == "__main__":
    main()
