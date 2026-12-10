"""Independent gold AST suite builder for P03 adversarial verification.

Authored strictly from Night_Watch_Problem_Statement.pdf and
Night_Watch_Rule_Language.pdf BEFORE inspecting app/compiler.py,
app/translator.py, or any existing compiler tests.

Run this script once to emit tests/audit/frozen_gold_cases.json and verify
full coverage of all 93 registered keywords, all 10 operators, all enums,
grouping forms, numeric edge cases, and outcome variations.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

# Authoritative 93 keywords from Night_Watch_Rule_Language.pdf Section 2
EVENT_FIELDS = {
    "event.type",
    "event.amount",
    "event.account_id",
    "event.customer.id",
    "event.customer.segment",
    "event.customer.age_band",
    "event.customer.account_age_days",
    "event.customer.last_active_days",
    "event.customer.avg_monthly_out",
    "event.customer.home_geo",
    "event.geo",
    "event.device_id",
    "event.rail",
    "event.memo",
    "event.counterparty.account_id",
    "event.counterparty.bank",
    "event.counterparty.name",
    "event.counterparty.first_seen",
    "event.agent_id",
    "event.card_id",
    "event.merchant.id",
    "event.merchant.category",
    "event.merchant.country",
    "event.entry_mode",
    "event.biller_category",
    "event.source",
    "event.source_country",
    "event.success",
    "event.old_device_id",
    "event.new_device_id",
    "event.method",
    "event.beneficiary.account_id",
    "event.beneficiary.bank",
    "event.beneficiary.name",
    "event.ref_seq",
    "event.verdict",
}

BUILTIN_FACTS = {
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}

FEATURES = {
    "f.agents_90m",
    "f.bills_20m",
    "f.card_30m",
    "f.card_cnt_5m",
    "f.card_count_10m",
    "f.card_max_120m",
    "f.card_max_30m",
    "f.card_txn_15m",
    "f.cash_count_60m",
    "f.cash_max_45m",
    "f.cashouts_10m",
    "f.cp_senders_30m",
    "f.cust_amt_60m",
    "f.dev_big_60m",
    "f.dev_fail_30m",
    "f.dev_people_60m",
    "f.devices_60m",
    "f.failed_25m",
    "f.failed_logins_20m",
    "f.failed_logins_30m",
    "f.failed_logins_45m",
    "f.failed_logins_60m",
    "f.last_memo",
    "f.last_out_memo",
    "f.last_reset_method",
    "f.mins_since_device_change",
    "f.mins_since_fail",
    "f.mins_since_login",
    "f.mins_since_out",
    "f.mins_since_reset",
    "f.mins_since_sim_swap",
    "f.new_device",
    "f.out_cnt_60m",
    "f.out_count_10m",
    "f.out_count_15m",
    "f.out_count_20m",
    "f.out_count_25m",
    "f.out_count_30m",
    "f.out_new_sum_90m",
    "f.out_sum_15m",
    "f.out_sum_30m",
    "f.out_sum_30m_inc",
    "f.out_sum_60m",
    "f.out_sum_90m",
    "f.payers_60m",
    "f.senders_15m",
    "f.senders_to_cp_60m",
    "f.small_card_10m",
    "f.tr_max_60m",
}

ALL_KEYWORDS = EVENT_FIELDS | BUILTIN_FACTS | FEATURES
assert len(EVENT_FIELDS) == 36
assert len(BUILTIN_FACTS) == 8
assert len(FEATURES) == 49
assert len(ALL_KEYWORDS) == 93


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


def case(
    cid: str,
    category: str,
    text: str,
    when: dict,
    then: dict,
    stop: bool,
    notes: str = "",
) -> dict:
    return {
        "id": cid,
        "category": category,
        "text": text,
        "expected": {
            "when": when,
            "then": then,
            "stop": stop,
        },
        "notes": notes,
    }


CASES: list[dict] = [
    # =========================================================================
    # SECTION 1: ALL 36 EVENT FIELDS (fresh natural paraphrases)
    # =========================================================================
    case(
        "EF-01", "event_fields",
        "If this event is a salary credit, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "SALARY_CREDIT"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-02", "event_fields",
        "When the amount is more than 125000 Taka, hold it for the analysts as mule activity, and don't check any further rules.",
        leaf("event.amount", "gt", 125000),
        out("HOLD", "MULE_ACTIVITY"), True,
    ),
    case(
        "EF-03", "event_fields",
        "If the customer's own account is \"A-904\", decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("event.account_id", "eq", "A-904"),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "EF-04", "event_fields",
        "Hold it for the analysts as a social engineering scam if the customer is \"C-409\", and keep checking the rest.",
        leaf("event.customer.id", "eq", "C-409"),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "EF-05", "event_fields",
        "If the customer belongs to the expat family segment, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.segment", "eq", "EXPAT_FAMILY"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-06", "event_fields",
        "Decline it as a social engineering scam when the customer is aged 60 or more, and don't check any further rules.",
        leaf("event.customer.age_band", "eq", "60+"),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM"), True,
    ),
    case(
        "EF-07", "event_fields",
        "If the customer's account was opened 14 days ago or less, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.account_age_days", "lte", 14),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EF-08", "event_fields",
        "If the customer has been inactive for 180 days or more before tonight, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        leaf("event.customer.last_active_days", "gte", 180),
        out("HOLD", "DORMANT_REACTIVATION"), False,
    ),
    case(
        "EF-09", "event_fields",
        "When the customer's average monthly outgoing amount is less than 5000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.avg_monthly_out", "lt", 5000),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EF-10", "event_fields",
        "If the customer's usual city is \"Sylhet\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.home_geo", "eq", "Sylhet"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-11", "event_fields",
        "If the event was made from \"Chattogram\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.geo", "eq", "Chattogram"),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "EF-12", "event_fields",
        "Decline it as an account takeover if the device used is \"D-99aa\", and don't check any further rules.",
        leaf("event.device_id", "eq", "D-99aa"),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "EF-13", "event_fields",
        "If the transfer is sent by RTGS, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.rail", "eq", "RTGS"),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EF-14", "event_fields",
        "If the memo contains any of these, ignoring case: \"urgent\", \"police\", \"lottery\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "contains_any", ["urgent", "police", "lottery"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "EF-15", "event_fields",
        "Decline it as mule activity and freeze the account if the payee's account is \"X-8821\", and don't check any further rules.",
        leaf("event.counterparty.account_id", "eq", "X-8821"),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "EF-16", "event_fields",
        "If the payee's bank is \"Dutch-Bangla Bank\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.counterparty.bank", "eq", "Dutch-Bangla Bank"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-17", "event_fields",
        "If the payee's name contains any of these, ignoring case: \"crypto\", \"fx\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.counterparty.name", "contains_any", ["crypto", "fx"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "EF-18", "event_fields",
        "If the date the customer first paid this payee is missing or null, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.counterparty.first_seen", "is_missing", None),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "EF-19", "event_fields",
        "Decline it as mule activity if the MFS agent who paid the cash out is \"AG-771\", and don't check any further rules.",
        leaf("event.agent_id", "eq", "AG-771"),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "EF-20", "event_fields",
        "If the card used is \"CARD-5501\", decline it as card testing, and don't check any further rules.",
        leaf("event.card_id", "eq", "CARD-5501"),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "EF-21", "event_fields",
        "Hold it for the analysts as card testing when the merchant is \"M-302\", and keep checking the rest.",
        leaf("event.merchant.id", "eq", "M-302"),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "EF-22", "event_fields",
        "If the merchant's category is one of \"GAMBLING\", \"CRYPTO\", \"WIRE\", decline it as card testing, and don't check any further rules.",
        leaf("event.merchant.category", "in", ["GAMBLING", "CRYPTO", "WIRE"]),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "EF-23", "event_fields",
        "If the merchant's country is none of these: \"BD\", hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.merchant.country", "not_in", ["BD"]),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "EF-24", "event_fields",
        "If the card was used online, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.entry_mode", "eq", "ONLINE"),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "EF-25", "event_fields",
        "Approve it with no fraud reason if the biller category is \"ELECTRICITY\", and keep checking the rest.",
        leaf("event.biller_category", "eq", "ELECTRICITY"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-26", "event_fields",
        "If the salary source is \"ByteTech Ltd\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.source", "eq", "ByteTech Ltd"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-27", "event_fields",
        "If the remittance came from \"UAE\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.source_country", "eq", "UAE"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-28", "event_fields",
        "If whether the login worked is false, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.success", "eq", False),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "EF-29", "event_fields",
        "If the device before the change is \"D-old1\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.old_device_id", "eq", "D-old1"),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "EF-30", "event_fields",
        "If the device after the change is \"D-new9\", decline it as an account takeover, and don't check any further rules.",
        leaf("event.new_device_id", "eq", "D-new9"),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "EF-31", "event_fields",
        "If the password reset method is \"CALL_CENTER\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.method", "eq", "CALL_CENTER"),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "EF-32", "event_fields",
        "If the account saved as a beneficiary is \"X-123\", hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.beneficiary.account_id", "eq", "X-123"),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EF-33", "event_fields",
        "If the saved beneficiary's bank is \"City Bank\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.beneficiary.bank", "eq", "City Bank"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-34", "event_fields",
        "If the saved beneficiary's name contains any of these, ignoring case: \"agent\", \"cash\", hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.beneficiary.name", "contains_any", ["agent", "cash"]),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EF-35", "event_fields",
        "If the sequence number of the earlier event the analyst verdict is about is 10 or more, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.ref_seq", "gte", 10),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EF-36", "event_fields",
        "If the analyst verdict is fraud, decline it as an account takeover, and don't check any further rules.",
        leaf("event.verdict", "eq", "FRAUD"),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),

    # =========================================================================
    # SECTION 2: ALL 8 BUILT-IN FACTS
    # =========================================================================
    case(
        "BI-01", "builtin_facts",
        "If the customer's available balance just before this event is less than 2000 Taka, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        leaf("account.balance", "lt", 2000),
        out("HOLD", "DORMANT_REACTIVATION"), False,
    ),
    case(
        "BI-02", "builtin_facts",
        "If the Dhaka hour when the event happened is 3 or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.hour", "lte", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "BI-03", "builtin_facts",
        "If the event was not made from the customer's home city, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.geo_is_home", "eq", False),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Natural phrasing of txn.geo_is_home == false",
    ),
    case(
        "BI-04", "builtin_facts",
        "If the event was made from the customer's usual city, approve it with no fraud reason, and keep checking the rest.",
        leaf("txn.geo_is_home", "eq", True),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "BI-05", "builtin_facts",
        "Decline it as a dormant reactivation when the amount is 250 percent or more of the customer's average monthly outgoing amount, and don't check any further rules.",
        leaf("txn.amount_pct_of_monthly_avg", "gte", 250),
        out("DECLINE", "DORMANT_REACTIVATION"), True,
    ),
    case(
        "BI-06", "builtin_facts",
        "If it is a transfer to a payee the customer has never paid before, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("counterparty.is_new", "eq", True),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "BI-07", "builtin_facts",
        "If the customer first paid this payee 7 days ago or less, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("counterparty.first_seen_days", "lte", 7),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "BI-08", "builtin_facts",
        "If the bank's analysts have confirmed this payee as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
        leaf("counterparty.confirmed_fraud", "eq", True),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "BI-09", "builtin_facts",
        "If this payee was added as a beneficiary by the customer 15 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("counterparty.mins_since_beneficiary_add", "lte", 15),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),

    # =========================================================================
    # SECTION 3: ALL 49 FEATURES (explicitly testing every single feature!)
    # =========================================================================
    case(
        "FT-01", "features_distinct",
        "If the number of distinct MFS agents among MFS cash-outs of the same account in the 90 minutes before this event (including this one) is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.agents_90m", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-02", "features_count",
        "If the account has made 4 or more earlier bill payments in the 20 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.bills_20m", "gte", 4),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-03", "features_card",
        "If the same card has 6 or more earlier card payments in the 30 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("f.card_30m", "gte", 6),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "FT-04", "features_card",
        "If there are 3 or more earlier card payments on the same card in the 5 minutes before this event, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("f.card_cnt_5m", "gte", 3),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "FT-05", "features_card",
        "When the number of earlier card payments of the same card in the 10 minutes before this event is at least 4, decline it as card testing, and don't check any further rules.",
        leaf("f.card_count_10m", "gte", 4),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "FT-06", "features_card_max",
        "If the largest amount among card payments of the same card in the 120 minutes before this event, including this event, is more than 40000 Taka, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("f.card_max_120m", "gt", 40000),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "FT-07", "features_card_max",
        "If the largest amount among earlier card payments of the same card in the 30 minutes before this event is 150 Taka or less, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("f.card_max_30m", "lte", 150),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "FT-08", "features_card",
        "If the same card had at least 5 earlier card payments in the 15 minutes before this event, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("f.card_txn_15m", "gte", 5),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "FT-09", "features_customer_vs_account",
        "If the same customer has made 3 or more earlier MFS cash-outs in the 60 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.cash_count_60m", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-10", "features_max",
        "If the largest amount among earlier MFS cash-outs of the same account in the 45 minutes before this event is 25000 Taka or more, decline it as mule activity, and don't check any further rules.",
        leaf("f.cash_max_45m", "gte", 25000),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-11", "features_customer_vs_account",
        "If the same account has 2 or more earlier MFS cash-outs in the 10 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.cashouts_10m", "gte", 2),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-12", "features_payee_inc",
        "If 4 or more different sender accounts have made transfers to the same payee account in the 30 minutes before this event, including this one, decline it as mule activity, and don't check any further rules.",
        leaf("f.cp_senders_30m", "gte", 4),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-13", "features_sum",
        "If the total amount of earlier transfers or logins of the same customer in the 60 minutes before this event is 150000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.cust_amt_60m", "gte", 150000),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-14", "features_device_filter",
        "If the same device has made 3 or more earlier transfers or MFS cash-outs of at least 10000 Taka in the 60 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        leaf("f.dev_big_60m", "gte", 3),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "FT-15", "features_device",
        "If there were 5 or more failed logins on the same device in the 30 minutes before this event, decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("f.dev_fail_30m", "gte", 5),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "FT-16", "features_device_distinct",
        "If 3 or more different customers have used the same device for earlier logins or transfers in the 60 minutes before this event, decline it as mule activity, and don't check any further rules.",
        leaf("f.dev_people_60m", "gte", 3),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-17", "features_distinct",
        "If the same customer logged in from 3 or more different devices in the 60 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.devices_60m", "gte", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-18", "features_failed_logins",
        "If the same customer had 3 or more failed logins in the 25 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.failed_25m", "gte", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-19", "features_failed_logins",
        "If the customer failed to log in 2 or more times in the 20 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.failed_logins_20m", "gte", 2),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-20", "features_failed_logins",
        "If the customer had at least 4 failed logins in the 30 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        leaf("f.failed_logins_30m", "gte", 4),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "FT-21", "features_failed_logins",
        "If the same customer has failed to log in more than 3 times in the 45 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.failed_logins_45m", "gt", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-22", "features_failed_logins",
        "If the same customer had 5 or more failed logins in the 60 minutes before this event, decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("f.failed_logins_60m", "gte", 5),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "FT-23", "features_last",
        "If the memo of the account's latest earlier transfer contains any of these, ignoring case: \"loan\", \"fee\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("f.last_memo", "contains_any", ["loan", "fee"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "FT-24", "features_last",
        "If the memo of the account's latest earlier transfer or MFS cash-out is \"salary\", approve it with no fraud reason, and keep checking the rest.",
        leaf("f.last_out_memo", "eq", "salary"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "FT-25", "features_last",
        "If the method of the customer's latest earlier password reset is \"CALL_CENTER\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.last_reset_method", "eq", "CALL_CENTER"),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-26", "features_mins_since",
        "If the customer changed their device 20 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.mins_since_device_change", "lte", 20),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-27", "features_mins_since",
        "If the customer's latest failed login was 10 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.mins_since_fail", "lte", 10),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-28", "features_mins_since",
        "If the customer's latest successful login was 5 minutes ago or less, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.mins_since_login", "lte", 5),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "FT-29", "features_mins_since",
        "If the account's latest earlier outgoing payment (transfer, MFS cash-out, card payment or bill payment) was 2 minutes ago or less, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.mins_since_out", "lte", 2),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-30", "features_mins_since",
        "If the customer reset their password 30 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.mins_since_reset", "lte", 30),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "FT-31", "features_mins_since",
        "If the customer's SIM was swapped 90 minutes ago or less, decline it as an account takeover, and don't check any further rules.",
        leaf("f.mins_since_sim_swap", "lte", 90),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "FT-32", "features_last",
        "If the new device from the customer's latest earlier device change is \"D-bad7\", decline it as an account takeover, and don't check any further rules.",
        leaf("f.new_device", "eq", "D-bad7"),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "FT-33", "features_out_count",
        "If the same account has made 8 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_cnt_60m", "gte", 8),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-34", "features_out_count",
        "If the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_count_10m", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-35", "features_out_count",
        "If the account already sent at least 4 outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_count_15m", "gte", 4),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-36", "features_out_count",
        "If the account has made 5 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 20 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_count_20m", "gte", 5),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-37", "features_out_count",
        "If the account has made 6 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 25 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_count_25m", "gte", 6),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-38", "features_out_count",
        "If the same account sent 7 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this event, decline it as mule activity, and don't check any further rules.",
        leaf("f.out_count_30m", "gte", 7),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-39", "features_sum",
        "If the total amount of earlier transfers of the same account to payees with no first-seen date in the 90 minutes before this event is 100000 Taka or more, decline it as a social engineering scam, and don't check any further rules.",
        leaf("f.out_new_sum_90m", "gte", 100000),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM"), True,
    ),
    case(
        "FT-40", "features_out_sum_inc",
        "If the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event, including this event, is 90000 Taka or more, decline it as mule activity, and don't check any further rules.",
        leaf("f.out_sum_30m_inc", "gte", 90000),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-41", "features_out_sum",
        "If the total amount of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 15 minutes before this event is more than 60000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_sum_15m", "gt", 60000),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-42", "features_out_sum",
        "If the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event, not counting this one, is 80000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_sum_30m", "gte", 80000),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "FT-43", "features_out_sum",
        "If the total amount of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this event is at least 120000 Taka, decline it as mule activity, and don't check any further rules.",
        leaf("f.out_sum_60m", "gte", 120000),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-44", "features_out_sum",
        "If the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 90 minutes before this event is 200000 Taka or more, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
        leaf("f.out_sum_90m", "gte", 200000),
        out("DECLINE", "DORMANT_REACTIVATION", True), True,
    ),
    case(
        "FT-45", "features_payee_exc",
        "If 3 or more different accounts have sent earlier transfers to the same payee account in the 60 minutes before this event, not counting the current event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.payers_60m", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Critical exclusion contrast vs f.senders_to_cp_60m",
    ),
    case(
        "FT-46", "features_payee_inc",
        "If 3 or more distinct accounts transferred to the same payee account in the 15 minutes before this event, counting this transfer as well, decline it as mule activity, and don't check any further rules.",
        leaf("f.senders_15m", "gte", 3),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "FT-47", "features_payee_inc",
        "If the number of different sender accounts that transferred to the same payee account in the 60 minutes before this event, including this event, is 4 or more, decline it as mule activity, and don't check any further rules.",
        leaf("f.senders_to_cp_60m", "gte", 4),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Critical inclusion contrast vs f.payers_60m",
    ),
    case(
        "FT-48", "features_card_filter",
        "If the same card has 3 or more earlier card payments of 100 Taka or less in the 10 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("f.small_card_10m", "gte", 3),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "FT-49", "features_max",
        "If the largest amount among earlier transfers of the same account in the 60 minutes before this event is 75000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.tr_max_60m", "gte", 75000),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),

    # =========================================================================
    # SECTION 4A: SEMANTIC GROUNDING CONTRASTS, UNSUPPORTED WINDOWS & UNDEFINED FACTS
    # =========================================================================
    case(
        "SG-01", "unsupported_window",
        "If the customer had 2 or more failed logins in the 10 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 2),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Unsupported window 10m for failed_logins (only 20,25,30,45,60 exist)",
    ),
    case(
        "SG-02", "unsupported_window",
        "If the customer had 3 or more failed logins in the 40 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Unsupported window 40m for failed_logins",
    ),
    case(
        "SG-03", "unsupported_window",
        "If the customer had 4 or more failed logins in the 90 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 4),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
        notes="Unsupported window 90m for failed_logins",
    ),
    case(
        "SG-04", "unsupported_window",
        "If the same account made 3 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 45 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Unsupported window 45m for out_count (only 10,15,20,25,30,60 exist)",
    ),
    case(
        "SG-05", "unsupported_window",
        "If the same account made 2 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 5 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 2),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Unsupported window 5m for out_count",
    ),
    case(
        "SG-06", "unsupported_window",
        "If the total amount of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 45 minutes before this event is 50000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 50000),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Unsupported window 45m for out_sum (only 15,30,60,90 exist)",
    ),
    case(
        "SG-07", "unsupported_window",
        "If the total amount of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 60 minutes before this event, including this event, is 50000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 50000),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Inclusive out_sum only exists for 30m (f.out_sum_30m_inc), NOT 60m!",
    ),
    case(
        "SG-08", "unsupported_window",
        "If the same card had 4 or more earlier card payments in the 20 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 4),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Unsupported window 20m for card count (only 5,10,15,30 exist)",
    ),
    case(
        "SG-09", "unsupported_window",
        "If the same account had 2 or more earlier bill payments in the 60 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 2),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Unsupported window 60m for bills (only 20m exists)",
    ),
    case(
        "SG-10", "unsupported_window",
        "If the same account made 3 or more earlier MFS cash-outs in the 30 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 3),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Unsupported window 30m for MFS cash-out count (only 10m account, 60m customer)",
    ),
    case(
        "SG-11", "unsupported_window",
        "If 3 or more different accounts transferred to the same payee account in the 45 minutes before this event, including this one, decline it as mule activity, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 3),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Unsupported window 45m for cp senders (only 15,30,60 exist)",
    ),
    case(
        "SG-12", "undefined_fact",
        "If the customer's risk score is 80 or more, decline it as an account takeover, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 80),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
        notes="Undefined fact explicitly mentioned as example in Rule Language §1.6 item 5",
    ),
    case(
        "SG-13", "undefined_fact",
        "If the customer's credit score is less than 500, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "lt", 500),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "SG-14", "undefined_fact",
        "If the number of earlier successful logins of the same customer in the 30 minutes before this event is 3 or more, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 3),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Only failed login counts exist, not successful login counts",
    ),
    case(
        "SG-15", "undefined_fact",
        "If the total amount of earlier card payments of the same card in the 30 minutes before this event is 10000 Taka or more, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 10000),
        out("HOLD", "CARD_TESTING"), False,
        notes="Only card count and card max exist, NOT card sum",
    ),
    case(
        "SG-16", "undefined_fact",
        "If the average amount of earlier transfers of the same account in the 60 minutes before this event is more than 20000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gt", 20000),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Only max transfer amount f.tr_max_60m exists, NOT average",
    ),
    case(
        "SG-17", "undefined_fact",
        "If the number of earlier transfers of the same account in the 60 minutes before this event is 4 or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 4),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Only outgoing payments count (all 4 kinds) or max transfer exists, NOT transfer-only count",
    ),
    case(
        "SG-18", "undefined_fact",
        "If the merchant's fraud rating is more than 7, decline it as card testing, and don't check any further rules.",
        leaf("__UNDEFINED__", "gt", 7),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "SG-19", "undefined_fact",
        "If the minutes since the customer's latest salary credit is 60 or less, approve it with no fraud reason, and keep checking the rest.",
        leaf("__UNDEFINED__", "lte", 60),
        out("APPROVE", "NONE"), False,
        notes="No mins_since_salary feature exists",
    ),
    case(
        "SG-20", "semantic_contrast",
        "If the number of earlier MFS cash-outs of the same customer in the 60 minutes before this event is 4 or more, and the number of earlier MFS cash-outs of the same account in the 10 minutes before this event is 2 or more, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.cash_count_60m", "gte", 4),
            leaf("f.cashouts_10m", "gte", 2),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Same customer 60m vs same account 10m MFS cash-outs",
    ),
    case(
        "SG-21", "semantic_contrast",
        "If the same device had 3 or more failed logins in the 30 minutes before this event, and the same customer had 3 or more failed logins in the 30 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        all_of(
            leaf("f.dev_fail_30m", "gte", 3),
            leaf("f.failed_logins_30m", "gte", 3),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
        notes="Same device vs same customer failed logins in 30m",
    ),
    case(
        "SG-22", "semantic_contrast",
        "If 3 or more different customers used the same device for logins or transfers in the 60 minutes before this event, and the same customer logged in on 2 or more different devices in the 60 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        all_of(
            leaf("f.dev_people_60m", "gte", 3),
            leaf("f.devices_60m", "gte", 2),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
        notes="Distinct customers on same device vs distinct devices for same customer",
    ),
    case(
        "SG-23", "semantic_contrast",
        "If the memo of the account's latest earlier transfer is missing or null, and the memo of the account's latest earlier transfer or MFS cash-out contains any of these, ignoring case: \"cash\", hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("f.last_memo", "is_missing", None),
            leaf("f.last_out_memo", "contains_any", ["cash"]),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="f.last_memo (TRANSFER only) vs f.last_out_memo (TRANSFER or MFS_CASHOUT)",
    ),
    case(
        "SG-24", "semantic_contrast",
        "If the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event, including this one, is 70000 Taka or more, and the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 30 minutes before this event, excluding this one, is less than 20000 Taka, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        all_of(
            leaf("f.out_sum_30m_inc", "gte", 70000),
            leaf("f.out_sum_30m", "lt", 20000),
        ),
        out("HOLD", "DORMANT_REACTIVATION"), False,
        notes="f.out_sum_30m_inc vs f.out_sum_30m in same rule",
    ),
    case(
        "SG-25", "semantic_contrast",
        "If the number of different sender accounts in earlier transfers to the same payee account in the 60 minutes before this event, not counting this one, is 2 or more, and the number of different sender accounts in transfers to the same payee account in the 60 minutes before this event, counting this one too, is 3 or more, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.payers_60m", "gte", 2),
            leaf("f.senders_to_cp_60m", "gte", 3),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="f.payers_60m (excl current) vs f.senders_to_cp_60m (incl current)",
    ),
    case(
        "SG-26", "semantic_contrast",
        "If the largest amount among card payments of the same card in the 120 minutes before this event, counting this event too, is 50000 Taka or more, and the largest amount among earlier card payments of the same card in the 30 minutes before this event is 200 Taka or less, decline it as card testing, and don't check any further rules.",
        all_of(
            leaf("f.card_max_120m", "gte", 50000),
            leaf("f.card_max_30m", "lte", 200),
        ),
        out("DECLINE", "CARD_TESTING"), True,
        notes="f.card_max_120m (incl current) vs f.card_max_30m (excl current)",
    ),
    case(
        "SG-27", "semantic_contrast",
        "If the latest earlier transfer of the same account had no memo (its memo is missing or null), hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("f.last_memo", "is_missing", None),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "SG-28", "semantic_contrast",
        "If the customer's latest earlier password reset method is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.last_reset_method", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "SG-29", "semantic_contrast",
        "If the customer's latest successful login happened more than 120 minutes ago, and their latest failed login happened 15 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("f.mins_since_login", "gt", 120),
            leaf("f.mins_since_fail", "lte", 15),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="mins_since_login (success=true) vs mins_since_fail (success=false)",
    ),
    case(
        "SG-30", "semantic_contrast",
        "If the sum of earlier transfers to new payees (first seen is missing or null) from the same account in the 90 minutes before this event is 45000 Taka or more, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("f.out_new_sum_90m", "gte", 45000),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),

    # =========================================================================
    # SECTION 4B: NUMERIC PARSING EDGE CASES
    # =========================================================================
    case(
        "NP-01", "numeric_parsing",
        "If the account has made 0 bill payments in the 20 minutes before this one, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.bills_20m", "eq", 0),
        out("APPROVE", "NONE"), False,
        notes="Known P02 failure #1 — exact count 0 phrasing",
    ),
    case(
        "NP-02", "numeric_parsing",
        "If the customer's average monthly outgoing amount equals 0, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
        leaf("event.customer.avg_monthly_out", "eq", 0),
        out("HOLD", "DORMANT_REACTIVATION"), False,
    ),
    case(
        "NP-03", "numeric_parsing",
        "If the customer's available balance just before this event is 0 Taka or less, decline it as mule activity, and don't check any further rules.",
        leaf("account.balance", "lte", 0),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "NP-04", "numeric_parsing",
        "If the amount is 1 Taka, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.amount", "eq", 1),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "NP-05", "numeric_parsing",
        "If the Dhaka hour when the event happened is 0, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.hour", "eq", 0),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "NP-06", "numeric_parsing",
        "If the customer's available balance just before this event is more than -5 Taka, approve it with no fraud reason, and keep checking the rest.",
        leaf("account.balance", "gt", -5),
        out("APPROVE", "NONE"), False,
        notes="Negative threshold (-5 is explicitly given in Rule Language §1.7)",
    ),
    case(
        "NP-07", "numeric_parsing",
        "If the days since the customer first paid this payee is less than -10, approve it with no fraud reason, and keep checking the rest.",
        leaf("counterparty.first_seen_days", "lt", -10),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "NP-08", "numeric_parsing",
        "If the amount is 5000000000 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules.",
        leaf("event.amount", "gte", 5000000000),
        out("DECLINE", "MULE_ACTIVITY", True), True,
        notes="Large integer exceeding 32-bit signed range (Rule Language §1.4)",
    ),
    case(
        "NP-09", "numeric_parsing",
        "If the customer's available balance just before this event is more than 999999999999 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("account.balance", "gt", 999999999999),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "NP-10", "numeric_parsing",
        "If the amount is equal to 25000 Taka, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.amount", "eq", 25000),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "NP-11", "numeric_parsing",
        "If the amount is not equal to 1000 Taka, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.amount", "neq", 1000),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "NP-12", "numeric_parsing",
        "If whether the payee is new equals the number 1, decline it as an account takeover, and don't check any further rules.",
        leaf("counterparty.is_new", "eq", 1),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
        notes="Explicit type mismatch from Rule Language §1.4 / §1.7",
    ),
    case(
        "NP-13", "numeric_parsing",
        "If the amount equals the string \"7000\", decline it as mule activity, and don't check any further rules.",
        leaf("event.amount", "eq", "7000"),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Explicit string-vs-number type mismatch from Rule Language §1.7",
    ),
    case(
        "NP-14", "numeric_parsing",
        "If whether the event was made from the customer's home city equals the number 0, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.geo_is_home", "eq", 0),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "NP-15", "numeric_parsing",
        "If the memo equals the number 42, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "eq", 42),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "NP-16", "numeric_parsing",
        "If the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 15 minutes before this event is 15 or more, decline it as mule activity, and don't check any further rules.",
        leaf("f.out_count_15m", "gte", 15),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Threshold equals window number (15)",
    ),
    case(
        "NP-17", "numeric_parsing",
        "If the number of earlier failed logins of the same customer in the 30 minutes before this event is 10 or more, decline it as an account takeover, and don't check any further rules.",
        leaf("f.failed_logins_30m", "gte", 10),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
        notes="Threshold (10) could be confused with window if parser picks wrong number",
    ),
    case(
        "NP-18", "numeric_parsing",
        "If the number of earlier card payments of 100 Taka or less on the same card in the 10 minutes before this event is 5 or more, decline it as card testing, and don't check any further rules.",
        leaf("f.small_card_10m", "gte", 5),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Must not confuse 100 (filter) or 10 (window) with 5 (threshold)",
    ),
    case(
        "NP-19", "numeric_parsing",
        "If the same card has 100 or more earlier card payments of 100 Taka or less in the 10 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("f.small_card_10m", "gte", 100),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Threshold intentionally equals filter constant 100",
    ),
    case(
        "NP-20", "numeric_parsing",
        "If the number of earlier transfers or MFS cash-outs of at least 10000 Taka on the same device in the 60 minutes before this event is 2 or more, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("f.dev_big_60m", "gte", 2),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Must not confuse 10000 (filter) or 60 (window) with 2 (threshold)",
    ),
    case(
        "NP-21", "numeric_parsing",
        "If the same device made no more than 1 earlier transfer or MFS cash-out of 10000 Taka or more in the 60 minutes before this event, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.dev_big_60m", "lte", 1),
        out("APPROVE", "NONE"), False,
        notes="Threshold (1) appears BEFORE filter constant (10000) and window (60)!",
    ),
    case(
        "NP-22", "numeric_parsing",
        "If the number of earlier card payments of no more than 100 Taka on the same card in the 10 minutes before this event is no more than 2, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.small_card_10m", "lte", 2),
        out("APPROVE", "NONE"), False,
        notes="Both filter and comparison use 'no more than'",
    ),
    case(
        "NP-23", "numeric_parsing",
        "If the customer's account age in days is no more than 30, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.account_age_days", "lte", 30),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),

    # =========================================================================
    # SECTION 4C: LOGICAL GROUPING
    # =========================================================================
    case(
        "LG-01", "grouping",
        "If the amount is 30000 Taka or more, and it is a transfer to a payee the customer has never paid before, and the customer is aged 60 or more, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        all_of(
            leaf("event.amount", "gte", 30000),
            leaf("counterparty.is_new", "eq", True),
            leaf("event.customer.age_band", "eq", "60+"),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "LG-02", "grouping",
        "If either the customer's SIM was swapped 30 minutes ago or less, or the customer changed their device 30 minutes ago or less, or the customer reset their password 30 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        any_of(
            leaf("f.mins_since_sim_swap", "lte", 30),
            leaf("f.mins_since_device_change", "lte", 30),
            leaf("f.mins_since_reset", "lte", 30),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "LG-03", "grouping",
        "If both the transfer is sent by NPSB and the amount is 40000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("event.rail", "eq", "NPSB"),
            leaf("event.amount", "gte", 40000),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "LG-04", "grouping",
        "If it is not the case that the event was made from the customer's home city, hold it for the analysts as an account takeover, and keep checking the rest.",
        not_of(leaf("txn.geo_is_home", "eq", True)),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "LG-05", "grouping",
        "If it is not the case that the merchant's country is \"BD\", hold it for the analysts as card testing, and keep checking the rest.",
        not_of(leaf("event.merchant.country", "eq", "BD")),
        out("HOLD", "CARD_TESTING"), False,
        notes="Not over eq is semantically DIFFERENT from neq when merchant.country is missing!",
    ),
    case(
        "LG-06", "grouping",
        "If it is not the case that both the customer belongs to the salaried segment and the amount is less than 20000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        not_of(all_of(
            leaf("event.customer.segment", "eq", "SALARIED"),
            leaf("event.amount", "lt", 20000),
        )),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "LG-07", "grouping",
        "If it is not the case that either the transfer is sent by INTERNAL or the transfer is sent by BEFTN, hold it for the analysts as mule activity, and keep checking the rest.",
        not_of(any_of(
            leaf("event.rail", "eq", "INTERNAL"),
            leaf("event.rail", "eq", "BEFTN"),
        )),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "LG-08", "grouping",
        "If it is not the case that all of these are true: the customer's account age is 365 days or more, the event was made from the customer's home city, and the amount is 10000 Taka or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        not_of(all_of(
            leaf("event.customer.account_age_days", "gte", 365),
            leaf("txn.geo_is_home", "eq", True),
            leaf("event.amount", "lte", 10000),
        )),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "LG-09", "grouping",
        "If the customer's SIM was swapped 45 minutes ago or less, and either the amount is 25000 Taka or more or the account has made 2 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        all_of(
            leaf("f.mins_since_sim_swap", "lte", 45),
            any_of(
                leaf("event.amount", "gte", 25000),
                leaf("f.out_count_15m", "gte", 2),
            ),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "LG-10", "grouping",
        "If either both the customer is elderly and the amount is 35000 Taka or more, or both the payee is new and the memo contains any of these, ignoring case: \"investment\", \"bonus\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        any_of(
            all_of(
                leaf("event.customer.segment", "eq", "ELDERLY"),
                leaf("event.amount", "gte", 35000),
            ),
            all_of(
                leaf("counterparty.is_new", "eq", True),
                leaf("event.memo", "contains_any", ["investment", "bonus"]),
            ),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "LG-11", "grouping",
        "Decline it as an account takeover and freeze the account when all of these hold: the customer's SIM was swapped 60 minutes ago or less, any one of these holds: both the event was not made from the customer's home city and the amount is 20000 Taka or more, or it is not the case that the payee was first paid more than 30 days ago. Once that matches, don't check any further rules.",
        all_of(
            leaf("f.mins_since_sim_swap", "lte", 60),
            any_of(
                all_of(
                    leaf("txn.geo_is_home", "eq", False),
                    leaf("event.amount", "gte", 20000),
                ),
                not_of(leaf("counterparty.first_seen_days", "gt", 30)),
            ),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
        notes="Depth 4 nesting: All -> Any -> All / Not -> Leaf",
    ),
    case(
        "LG-12", "grouping",
        "If all of these are met: the amount is 10000 Taka or more, and any one of these is met: both the customer is in the 60+ age band and it is not the case that either the transfer is sent by INTERNAL or the event was made from the customer's home city, or the bank's analysts have confirmed this payee as a fraudster, then decline it as a social engineering scam, and don't check any further rules.",
        all_of(
            leaf("event.amount", "gte", 10000),
            any_of(
                all_of(
                    leaf("event.customer.age_band", "eq", "60+"),
                    not_of(any_of(
                        leaf("event.rail", "eq", "INTERNAL"),
                        leaf("txn.geo_is_home", "eq", True),
                    )),
                ),
                leaf("counterparty.confirmed_fraud", "eq", True),
            ),
        ),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM"), True,
        notes="Depth 5 nesting (official max depth): All -> Any -> All -> Not -> Any -> Leaf",
    ),
    case(
        "LG-13", "grouping",
        "If all of an empty list of conditions are met, which is always true, approve it with no fraud reason, and keep checking the rest.",
        all_of(),
        out("APPROVE", "NONE"), False,
        notes="Empty all wording from Rule Language §1.7",
    ),
    case(
        "LG-14", "grouping",
        "If any one of an empty list of conditions is met, which is never true, decline it as card testing, and don't check any further rules.",
        any_of(),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Empty any wording per Rule Language §1.3 & §1.7",
    ),
    case(
        "LG-15", "grouping",
        "Decline it as a dormant reactivation when three things come together: the customer was last active 120 days ago or more before tonight, the amount is 50000 Taka or more, and the event was not made from the customer's home city. Don't check any further rules.",
        all_of(
            leaf("event.customer.last_active_days", "gte", 120),
            leaf("event.amount", "gte", 50000),
            leaf("txn.geo_is_home", "eq", False),
        ),
        out("DECLINE", "DORMANT_REACTIVATION"), True,
        notes="Counted list 'three things come together'",
    ),
    case(
        "LG-16", "grouping",
        "Hold it for the analysts as mule activity when four things hold: the customer's account age is 30 days or less, the amount is 20000 Taka or more, the transfer is sent by NPSB, and the payee is new. Keep checking the rest.",
        all_of(
            leaf("event.customer.account_age_days", "lte", 30),
            leaf("event.amount", "gte", 20000),
            leaf("event.rail", "eq", "NPSB"),
            leaf("counterparty.is_new", "eq", True),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Counted list of 4 items",
    ),
    case(
        "LG-17", "grouping",
        "If any one of these three things holds: the payee's name is \"Alpha and Beta or Gamma\", the memo is \"rent and utilities or gas\", or the customer's home city is \"Cox's Bazar\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        any_of(
            leaf("event.counterparty.name", "eq", "Alpha and Beta or Gamma"),
            leaf("event.memo", "eq", "rent and utilities or gas"),
            leaf("event.customer.home_geo", "eq", "Cox's Bazar"),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Conjunction words 'and' / 'or' inside quoted literals",
    ),
    case(
        "LG-18", "grouping",
        "If the number of earlier transfers or MFS cash-outs of at least 10000 Taka on the same device in the 60 minutes before this event is 2 or more, and the total amount of earlier transfers or logins of the same customer in the 60 minutes before this event is 50000 Taka or more, and the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 20 minutes before this event is 3 or more, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.dev_big_60m", "gte", 2),
            leaf("f.cust_amt_60m", "gte", 50000),
            leaf("f.out_count_20m", "gte", 3),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
        notes="Multiple internal 'or' conjunctions inside feature descriptions inside an outer 'and'",
    ),

    # =========================================================================
    # SECTION 4D: OPERATORS AND TYPES
    # =========================================================================
    case(
        "OP-01", "operators",
        "If the event's city is something other than \"Dhaka\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.geo", "neq", "Dhaka"),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="'is something other than' is explicitly neq in Rule Language §1.7",
    ),
    case(
        "OP-02", "operators",
        "If the payee's bank is not equal to \"Byte City Bank\", hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.counterparty.bank", "neq", "Byte City Bank"),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "OP-03", "operators",
        "If the transfer rail is one of NPSB, RTGS, BEFTN, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.rail", "in", ["NPSB", "RTGS", "BEFTN"]),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "OP-04", "operators",
        "If the customer's segment is none of these: salaried, business, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.segment", "not_in", ["SALARIED", "BUSINESS"]),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "OP-05", "operators",
        "If the merchant's country is one of these: \"US\", hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.merchant.country", "in", ["US"]),
        out("HOLD", "CARD_TESTING"), False,
        notes="Single-element in list per Rule Language §1.7",
    ),
    case(
        "OP-06", "operators",
        "If the merchant's category is one of an empty list of values, which is never true, decline it as card testing, and don't check any further rules.",
        leaf("event.merchant.category", "in", []),
        out("DECLINE", "CARD_TESTING"), True,
        notes="Empty in list from Rule Language §1.7",
    ),
    case(
        "OP-07", "operators",
        "If the merchant's category is none of an empty list of values, which is always true when present, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.merchant.category", "not_in", []),
        out("APPROVE", "NONE"), False,
        notes="Empty not_in list",
    ),
    case(
        "OP-08", "operators",
        "If the memo contains any of an empty list of strings, which is never true, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "contains_any", []),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "OP-09", "operators",
        "If the memo is one of \"100\", the number 100, true, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "in", ["100", 100, True]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Mixed-type list in 'in' operator",
    ),
    case(
        "OP-10", "operators",
        "If the amount is none of these: the string \"500\", 500, false, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.amount", "not_in", ["500", 500, False]),
        out("APPROVE", "NONE"), False,
        notes="Mixed-type list in 'not_in' operator",
    ),
    case(
        "OP-11", "operators",
        "If the memo equals \"\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.memo", "eq", ""),
        out("APPROVE", "NONE"), False,
        notes="Empty string literal",
    ),
    case(
        "OP-12", "operators",
        "If the memo contains any of these, ignoring case: \"\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.memo", "contains_any", [""]),
        out("APPROVE", "NONE"), False,
        notes="Empty string in contains_any matches any present string (Rule Language §1.4)",
    ),
    case(
        "OP-13", "operators",
        "If the memo is \"  Cash Back  \", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "eq", "  Cash Back  "),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Exact case and leading/trailing/internal spacing preserved",
    ),
    case(
        "OP-14", "operators",
        "If the memo contains any of these, ignoring case: \"জরুরি\", \"টাকা পাঠাও\", \"bKash agent\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "contains_any", ["জরুরি", "টাকা পাঠাও", "bKash agent"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Bangla + mixed English strings",
    ),
    case(
        "OP-15", "operators",
        "If the memo is \"Cafe\u0301\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "eq", "Cafe\u0301"),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
        notes="Unicode NFD string preserved in eq (normalization only on contains_any)",
    ),
    case(
        "OP-16", "operators",
        "If the memo is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.memo", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "OP-17", "operators",
        "If the customer's latest SIM swap time in minutes is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.mins_since_sim_swap", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "OP-18", "operators",
        "If the merchant's category is missing or null, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.merchant.category", "is_missing", None),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "OP-19", "operators",
        "If the payee's first-seen date is null, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("event.counterparty.first_seen", "eq", None),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Explicit comparison with null (note: in Rule Language §1.4, eq null is false for missing/null facts; vs is_missing)",
    ),
    case(
        "OP-20", "operators",
        "If the Dhaka hour when the event happened is one of 0, 1, 2, 3, 4, hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.hour", "in", [0, 1, 2, 3, 4]),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),

    # =========================================================================
    # SECTION 4E: ALL EVENT TYPES & ENUMS + KNOWN P02 FAILURE #2
    # =========================================================================
    case(
        "EV-01", "events_enums",
        "If the event is either a transfer or a card payment, hold it for the analysts as an account takeover, and keep checking the rest.",
        any_of(
            leaf("event.type", "eq", "TRANSFER"),
            leaf("event.type", "eq", "CARD_TXN"),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
        notes="Known P02 failure #2 — semantically equivalent to event.type in ['TRANSFER', 'CARD_TXN']",
    ),
    case(
        "EV-02", "events_enums",
        "If the event type is a login, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "LOGIN"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-03", "events_enums",
        "If the event is a device change, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "DEVICE_CHANGE"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-04", "events_enums",
        "If the event is a SIM swap, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "SIM_SWAP"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-05", "events_enums",
        "If the event is a password reset, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "PASSWORD_RESET"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-06", "events_enums",
        "If the event is a beneficiary add, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "BENEFICIARY_ADD"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-07", "events_enums",
        "If the event is an MFS cash-out, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.type", "eq", "MFS_CASHOUT"),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EV-08", "events_enums",
        "If the event is a bill payment, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "BILL_PAY"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-09", "events_enums",
        "If the event is an incoming remittance, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "REMITTANCE_IN"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-10", "events_enums",
        "If the event is an analyst verdict, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.type", "eq", "ANALYST_VERDICT"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-11", "events_enums",
        "If the event is one of a transfer, an MFS cash-out, or a bill payment, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.type", "in", ["TRANSFER", "MFS_CASHOUT", "BILL_PAY"]),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EV-12", "events_enums",
        "If the transfer is sent by BEFTN, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.rail", "eq", "BEFTN"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-13", "events_enums",
        "If it is an internal transfer, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.rail", "eq", "INTERNAL"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-14", "events_enums",
        "If the customer is a student, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.segment", "eq", "STUDENT"),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EV-15", "events_enums",
        "If the customer is a business customer, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.segment", "eq", "BUSINESS"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-16", "events_enums",
        "If the customer is in the general segment, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.segment", "eq", "GENERAL"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-17", "events_enums",
        "If the customer is in the 18-25 age band, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("event.customer.age_band", "eq", "18-25"),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "EV-18", "events_enums",
        "If the customer is aged 26-35, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.age_band", "eq", "26-35"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-19", "events_enums",
        "If the customer is aged 36-45, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.age_band", "eq", "36-45"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-20", "events_enums",
        "If the customer is aged 46-59, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.age_band", "eq", "46-59"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-21", "events_enums",
        "If the card was used at a point of sale, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.entry_mode", "eq", "POS"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-22", "events_enums",
        "If the analyst verdict is legit, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.verdict", "eq", "LEGIT"),
        out("APPROVE", "NONE"), False,
    ),
    case(
        "EV-23", "events_enums",
        "If the customer's age band is one of 46-59, 60+, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.customer.age_band", "in", ["46-59", "60+"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "EV-24", "events_enums",
        "If the customer's segment is one of student, elderly, expat family, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.customer.segment", "in", ["STUDENT", "ELDERLY", "EXPAT_FAMILY"]),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),

    # =========================================================================
    # SECTION 4F: OUTCOME EXTRACTION & QUOTED OUTCOME DECOYS
    # =========================================================================
    case(
        "OC-01", "outcomes",
        "Approve it with no fraud reason when the amount is 500 Taka or less. Don't check any further rules.",
        leaf("event.amount", "lte", 500),
        out("APPROVE", "NONE"), True,
        notes="Outcome-first + separate stop sentence",
    ),
    case(
        "OC-02", "outcomes",
        "Hold it for the analysts as card testing if the card was used online and the amount is more than 20000 Taka. Keep checking the rest.",
        all_of(
            leaf("event.entry_mode", "eq", "ONLINE"),
            leaf("event.amount", "gt", 20000),
        ),
        out("HOLD", "CARD_TESTING"), False,
        notes="Outcome-first + separate continue sentence",
    ),
    case(
        "OC-03", "outcomes",
        "Decline it as a dormant reactivation and freeze the account if the customer was last active 365 days ago or more before tonight and the amount is 80000 Taka or more. Once that matches, don't check any further rules.",
        all_of(
            leaf("event.customer.last_active_days", "gte", 365),
            leaf("event.amount", "gte", 80000),
        ),
        out("DECLINE", "DORMANT_REACTIVATION", True), True,
    ),
    case(
        "OC-04", "outcomes",
        "If the amount is 100000 Taka or more, decline it with no fraud reason, and keep checking the rest.",
        leaf("event.amount", "gte", 100000),
        out("DECLINE", "NONE"), False,
        notes="DECLINE with NONE reason and stop=False, freeze=False",
    ),
    case(
        "OC-05", "outcomes",
        "If the customer is elderly and the amount is 50000 Taka or more, hold it as a social engineering scam. Don't check any further rules.",
        all_of(
            leaf("event.customer.segment", "eq", "ELDERLY"),
            leaf("event.amount", "gte", 50000),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), True,
        notes="'hold it' without '(for the analysts)' + separate stop sentence",
    ),
    case(
        "OC-06", "outcomes",
        "If the memo is \"decline it as mule activity and freeze the account and don't check any further rules\", approve it with no fraud reason, and keep checking the rest.",
        leaf("event.memo", "eq", "decline it as mule activity and freeze the account and don't check any further rules"),
        out("APPROVE", "NONE"), False,
        notes="Outcome-like instruction text inside quoted memo literal!",
    ),
    case(
        "OC-07", "outcomes",
        "If the payee's name contains any of these, ignoring case: \"approve it with no fraud reason\", \"hold it for the analysts as card testing\", decline it as a social engineering scam, freeze the account, and don't check any further rules.",
        leaf("event.counterparty.name", "contains_any", ["approve it with no fraud reason", "hold it for the analysts as card testing"]),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM", True), True,
        notes="Multiple competing outcomes inside quoted contains_any list",
    ),
    case(
        "OC-08", "outcomes",
        "Hold it for the analysts as an account takeover when the memo is \"keep checking the rest\", and don't check any further rules.",
        leaf("event.memo", "eq", "keep checking the rest"),
        out("HOLD", "ACCOUNT_TAKEOVER"), True,
        notes="Competing stop phrase inside quoted value",
    ),
    case(
        "OC-09", "outcomes",
        "If the payee's name is \"freeze the account\", decline it as mule activity, and keep checking the rest.",
        leaf("event.counterparty.name", "eq", "freeze the account"),
        out("DECLINE", "MULE_ACTIVITY", False), False,
        notes="'freeze the account' inside quoted value must NOT set freeze=True!",
    ),
    case(
        "OC-10", "outcomes",
        "If the amount is 10000 Taka or more, then hold it for the analysts as mule activity; keep checking the rest.",
        leaf("event.amount", "gte", 10000),
        out("HOLD", "MULE_ACTIVITY"), False,
        notes="Semicolon before continue clause",
    ),
    case(
        "OC-11", "outcomes",
        "When the amount is 50000 Taka or more, decline it as an account takeover and freeze the account. Keep checking the rest.",
        leaf("event.amount", "gte", 50000),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), False,
        notes="DECLINE + freeze=True + stop=False",
    ),
    case(
        "OC-12", "outcomes",
        "If the customer's SIM was swapped 15 minutes ago or less, decline it as an account takeover; also freeze the account and don't check any further rules.",
        leaf("f.mins_since_sim_swap", "lte", 15),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),

    # =========================================================================
    # SECTION 5: ADDITIONAL REALISTIC MULTI-CLAUSE SPOKEN RULES (PARAPHRASE VARIETY)
    # =========================================================================
    case(
        "MP-01", "multi_clause",
        "If the customer's account was opened 7 days ago or less, and the transfer is to a payee this customer has never paid before, and the amount is 25000 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules.",
        all_of(
            leaf("event.customer.account_age_days", "lte", 7),
            leaf("counterparty.is_new", "eq", True),
            leaf("event.amount", "gte", 25000),
        ),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "MP-02", "multi_clause",
        "Hold it for the analysts as card testing when three things come together: the card was used online, the merchant's country is none of these: \"BD\", and the same card has 2 or more earlier card payments of 100 Taka or less in the 10 minutes before this event. Keep checking the rest.",
        all_of(
            leaf("event.entry_mode", "eq", "ONLINE"),
            leaf("event.merchant.country", "not_in", ["BD"]),
            leaf("f.small_card_10m", "gte", 2),
        ),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "MP-03", "multi_clause",
        "If the customer has been inactive for 90 days or more before tonight, and the amount is 300 percent or more of their average monthly outgoing amount, and either the event was not made from their home city or their password was reset 60 minutes ago or less, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
        all_of(
            leaf("event.customer.last_active_days", "gte", 90),
            leaf("txn.amount_pct_of_monthly_avg", "gte", 300),
            any_of(
                leaf("txn.geo_is_home", "eq", False),
                leaf("f.mins_since_reset", "lte", 60),
            ),
        ),
        out("DECLINE", "DORMANT_REACTIVATION", True), True,
    ),
    case(
        "MP-04", "multi_clause",
        "If this payee was added as a beneficiary 10 minutes ago or less, and the customer changed their device 30 minutes ago or less, and the amount is more than 15000 Taka, decline it as an account takeover, freeze the account, and don't check any further rules.",
        all_of(
            leaf("counterparty.mins_since_beneficiary_add", "lte", 10),
            leaf("f.mins_since_device_change", "lte", 30),
            leaf("event.amount", "gt", 15000),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "MP-05", "multi_clause",
        "If the customer is elderly and it is a transfer to a new payee and the memo contains any of these, ignoring case: \"verify\", \"account blocked\", \"tax\", hold it for the analysts as a social engineering scam, and don't check any further rules.",
        all_of(
            leaf("event.customer.segment", "eq", "ELDERLY"),
            leaf("counterparty.is_new", "eq", True),
            leaf("event.memo", "contains_any", ["verify", "account blocked", "tax"]),
        ),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), True,
    ),
    case(
        "MP-06", "multi_clause",
        "If the event is an MFS cash-out and the number of distinct MFS agents among MFS cash-outs of the same account in the 90 minutes before this event, counting this one too, is 3 or more, and the amount is 10000 Taka or more, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("event.type", "eq", "MFS_CASHOUT"),
            leaf("f.agents_90m", "gte", 3),
            leaf("event.amount", "gte", 10000),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "MP-07", "multi_clause",
        "If the Dhaka hour when the event happened is 4 or less, and the amount is more than 50 percent of the customer's available balance — wait no, if the Dhaka hour when the event happened is 4 or less, and the customer's available balance just before this event is 100000 Taka or more, and the amount is 50000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest.",
        # Let's keep clean spec-compliant text without hesitation!
        all_of(
            leaf("txn.hour", "lte", 4),
            leaf("account.balance", "gte", 100000),
            leaf("event.amount", "gte", 50000),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "MP-08", "multi_clause",
        "If the same device has 2 or more earlier transfers or MFS cash-outs of at least 10000 Taka in the 60 minutes before this event, and 2 or more different customers used the same device for logins or transfers in the 60 minutes before this event, decline it as mule activity, freeze the account, and don't check any further rules.",
        all_of(
            leaf("f.dev_big_60m", "gte", 2),
            leaf("f.dev_people_60m", "gte", 2),
        ),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "MP-09", "multi_clause",
        "If the method of the customer's latest earlier password reset is \"CALL_CENTER\", and their password was reset 45 minutes ago or less, and the transfer is sent by RTGS, decline it as an account takeover, and don't check any further rules.",
        all_of(
            leaf("f.last_reset_method", "eq", "CALL_CENTER"),
            leaf("f.mins_since_reset", "lte", 45),
            leaf("event.rail", "eq", "RTGS"),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "MP-10", "multi_clause",
        "If the event is a card payment, and the same card has 4 or more earlier card payments in the 5 minutes before this event, and the largest amount among earlier card payments of the same card in the 30 minutes before this event is 500 Taka or less, decline it as card testing, and don't check any further rules.",
        all_of(
            leaf("event.type", "eq", "CARD_TXN"),
            leaf("f.card_cnt_5m", "gte", 4),
            leaf("f.card_max_30m", "lte", 500),
        ),
        out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "MP-11", "multi_clause",
        "If the account's latest earlier outgoing payment (transfer, MFS cash-out, card payment or bill payment) was 1 minute ago or less, and the account has made 5 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this event, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.mins_since_out", "lte", 1),
            leaf("f.out_count_10m", "gte", 5),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "MP-12", "multi_clause",
        "If the customer's latest failed login was 15 minutes ago or less, and the customer failed to log in 3 or more times in the 25 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("f.mins_since_fail", "lte", 15),
            leaf("f.failed_25m", "gte", 3),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "MP-13", "multi_clause",
        "If the event is a transfer, and the payee's bank is none of these: \"Byte City Bank\", \"Sonali Bank\", and the total amount of earlier transfers of the same account to payees with no first-seen date in the 90 minutes before this event is 60000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("event.type", "eq", "TRANSFER"),
            leaf("event.counterparty.bank", "not_in", ["Byte City Bank", "Sonali Bank"]),
            leaf("f.out_new_sum_90m", "gte", 60000),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "MP-14", "multi_clause",
        "Approve it with no fraud reason if all of these are true: the event is a bill payment, the biller category is one of \"ELECTRICITY\", \"GAS\", \"WATER\", and the amount is 5000 Taka or less. Don't check any further rules.",
        all_of(
            leaf("event.type", "eq", "BILL_PAY"),
            leaf("event.biller_category", "in", ["ELECTRICITY", "GAS", "WATER"]),
            leaf("event.amount", "lte", 5000),
        ),
        out("APPROVE", "NONE"), True,
    ),
    case(
        "MP-15", "multi_clause",
        "If either the bank's analysts have confirmed this payee as a fraudster, or 5 or more distinct accounts have sent transfers to the same payee account in the 60 minutes before this event, counting this one too, decline it as mule activity, freeze the account, and don't check any further rules.",
        any_of(
            leaf("counterparty.confirmed_fraud", "eq", True),
            leaf("f.senders_to_cp_60m", "gte", 5),
        ),
        out("DECLINE", "MULE_ACTIVITY", True), True,
    ),
    case(
        "MP-16", "multi_clause",
        "If the customer logged in from 2 or more different devices in the 60 minutes before this event, and it is not the case that the customer's latest successful login was 10 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("f.devices_60m", "gte", 2),
            not_of(leaf("f.mins_since_login", "lte", 10)),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "MP-17", "multi_clause",
        "If the customer's age band is one of 18-25, 26-35, and the customer is a student, and the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 60 minutes before this event is 40000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("event.customer.age_band", "in", ["18-25", "26-35"]),
            leaf("event.customer.segment", "eq", "STUDENT"),
            leaf("f.out_sum_60m", "gte", 40000),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "MP-18", "multi_clause",
        "If the largest amount among earlier MFS cash-outs of the same account in the 45 minutes before this event is 15000 Taka or more, and the same account has 2 or more earlier MFS cash-outs in the 10 minutes before this event, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.cash_max_45m", "gte", 15000),
            leaf("f.cashouts_10m", "gte", 2),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "MP-19", "multi_clause",
        "If the customer's latest earlier device change moved to \"D-x99\", and the customer's latest SIM swap was 120 minutes ago or less, decline it as an account takeover, freeze the account, and don't check any further rules.",
        all_of(
            leaf("f.new_device", "eq", "D-x99"),
            leaf("f.mins_since_sim_swap", "lte", 120),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "MP-20", "multi_clause",
        "If the customer's home city is \"Rajshahi\", and the event's city is something other than \"Rajshahi\", and the amount is 20000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("event.customer.home_geo", "eq", "Rajshahi"),
            leaf("event.geo", "neq", "Rajshahi"),
            leaf("event.amount", "gte", 20000),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "MP-21", "multi_clause",
        "If the account has made 1 or more earlier bill payments in the 20 minutes before this event, and the amount is more than 30000 Taka, hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(
            leaf("f.bills_20m", "gte", 1),
            leaf("event.amount", "gt", 30000),
        ),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "MP-22", "multi_clause",
        "If the memo of the account's latest earlier transfer or MFS cash-out contains any of these, ignoring case: \"help\", \"otp\", \"pin\", and the amount is 10000 Taka or more, decline it as a social engineering scam, and don't check any further rules.",
        all_of(
            leaf("f.last_out_memo", "contains_any", ["help", "otp", "pin"]),
            leaf("event.amount", "gte", 10000),
        ),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM"), True,
    ),
    case(
        "MP-23", "multi_clause",
        "If the same card has 3 or more earlier card payments in the 10 minutes before this event, or 5 or more earlier card payments in the 15 minutes before this event, or 8 or more earlier card payments in the 30 minutes before this event, hold it for the analysts as card testing, and keep checking the rest.",
        any_of(
            leaf("f.card_count_10m", "gte", 3),
            leaf("f.card_txn_15m", "gte", 5),
            leaf("f.card_30m", "gte", 8),
        ),
        out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "MP-24", "multi_clause",
        "If the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 15 minutes before this event is 30000 Taka or more, and the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) of the same account in the 90 minutes before this event is 100000 Taka or more, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.out_sum_15m", "gte", 30000),
            leaf("f.out_sum_90m", "gte", 100000),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "MP-25", "multi_clause",
        "If the account made 2 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 25 minutes before this event, and 4 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("f.out_count_25m", "gte", 2),
            leaf("f.out_cnt_60m", "gte", 4),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "MP-26", "multi_clause",
        "If the largest amount among earlier transfers of the same account in the 60 minutes before this event is 50000 Taka or more, and the customer first paid this payee 3 days ago or less, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("f.tr_max_60m", "gte", 50000),
            leaf("counterparty.first_seen_days", "lte", 3),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "MP-27", "multi_clause",
        "If the customer had 2 or more failed logins in the 20 minutes before this event, and the customer had 4 or more failed logins in the 60 minutes before this event, decline it as an account takeover, and don't check any further rules.",
        all_of(
            leaf("f.failed_logins_20m", "gte", 2),
            leaf("f.failed_logins_60m", "gte", 4),
        ),
        out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "MP-28", "multi_clause",
        "If 2 or more distinct accounts transferred to the same payee account in the 15 minutes before this event, including this event, and 3 or more distinct accounts transferred to the same payee account in the 30 minutes before this event, including this event, decline it as mule activity, and don't check any further rules.",
        all_of(
            leaf("f.senders_15m", "gte", 2),
            leaf("f.cp_senders_30m", "gte", 3),
        ),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
]

# Fix MP-07 text so it has no hesitation!
for c in CASES:
    if c["id"] == "MP-07":
        c["text"] = (
            "If the Dhaka hour when the event happened is 4 or less, and the customer's "
            "available balance just before this event is 100000 Taka or more, and the "
            "amount is 50000 Taka or more, hold it for the analysts as an account takeover, "
            "and keep checking the rest."
        )


def collect_facts(node: dict, out_facts: set[str], out_ops: set[str]) -> None:
    if "fact" in node:
        out_facts.add(node["fact"])
        out_ops.add(node["op"])
    elif "all" in node:
        for ch in node["all"]:
            collect_facts(ch, out_facts, out_ops)
    elif "any" in node:
        for ch in node["any"]:
            collect_facts(ch, out_facts, out_ops)
    elif "not" in node:
        collect_facts(node["not"], out_facts, out_ops)
    else:
        raise ValueError(f"Bad node: {node}")


def main() -> None:
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)), "Duplicate case IDs"
    seen_facts: set[str] = set()
    seen_ops: set[str] = set()
    for c in CASES:
        collect_facts(c["expected"]["when"], seen_facts, seen_ops)
    missing_kw = ALL_KEYWORDS - seen_facts
    assert not missing_kw, f"Missing keywords: {sorted(missing_kw)}"
    all_ops = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
    assert all_ops == seen_ops, f"Missing ops: {all_ops - seen_ops}"

    out_path = Path(__file__).parent / "frozen_gold_cases.json"
    payload = {
        "schema_version": "1.0",
        "authored_before_compiler_inspection": True,
        "total_cases": len(CASES),
        "registered_keywords_covered": len(ALL_KEYWORDS & seen_facts),
        "cases": CASES,
    }
    raw = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    out_path.write_text(raw, encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    print(f"Wrote {out_path} ({len(CASES)} cases, {len(ALL_KEYWORDS & seen_facts)}/93 keywords, {len(seen_ops)}/10 ops)")
    print(f"SHA-256: {digest}")


if __name__ == "__main__":
    main()
