"""G02 (14 marks): 40 fresh specification-valid spoken rules with manually defined ASTs.

Prioritizes:
- Previously unseen historical-filter wording.
- Nested counted groups under negation.
- Unknown facts (including Taka-denominated unknown facts).
- Numeric units.
- Explicit grouping keys & possessives.
- Strict type mismatches.
- Outcome-first wording & multi-sentence freeze/stop.
- Quoted values containing logical and decision phrases.
"""

from __future__ import annotations

import pytest

from tests.audit.test_independent_compiler import (
    ast_to_dict,
    compile_single,
    dict_to_ast,
    exact_ast_equal,
    semantically_equivalent,
)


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


def case(cid: str, bucket: str, text: str, when: dict, then: dict, stop: bool) -> dict:
    return {"id": cid, "bucket": bucket, "text": text, "expected": {"when": when, "then": then, "stop": stop}}


G02_CASES: list[dict] = [
    # Unseen historical-filter wording (8)
    case(
        "G02-01", "hist_filter",
        "If this account sent 45000 Taka or more in earlier transfers to payees this customer has never paid before in the 90 minutes before this event, hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("f.out_new_sum_90m", "gte", 45000), out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "G02-02", "hist_filter",
        "Decline it as mule activity if this customer's account had earlier transfers to payees without a first-seen date totaling more than 60000 Taka in the 90 minutes before this event. Don't check any further rules.",
        leaf("f.out_new_sum_90m", "gt", 60000), out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "G02-03", "hist_filter",
        "If the same device made 3 or more earlier transfers or MFS cash-outs each of at least 10000 Taka in the 60 minutes before this event, decline it as an account takeover, freeze the account, and don't check any further rules.",
        leaf("f.dev_big_60m", "gte", 3), out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "G02-04", "hist_filter",
        "If this card had 4 or more earlier card payments of 100 Taka or less in the 10 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("f.small_card_10m", "gte", 4), out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "G02-05", "hist_filter",
        "If the same device had 2 or more earlier transfers or MFS cash-outs worth at least 10000 Taka in the 60 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.dev_big_60m", "gte", 2), out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "G02-06", "hist_filter",
        "If the same card made 0 earlier card payments of at most 100 Taka in the 10 minutes before this event, approve it with no fraud reason, and keep checking the rest.",
        leaf("f.small_card_10m", "eq", 0), out("APPROVE", "NONE"), False,
    ),
    case(
        "G02-07", "hist_filter",
        "Hold it for the analysts as an account takeover when the customer failed to log in 3 or more times in the 25 minutes before this event, and keep checking the rest.",
        leaf("f.failed_25m", "gte", 3), out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "G02-08", "hist_filter",
        "If the customer's latest successful login happened more than 90 minutes ago, and their latest failed login happened 10 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        all_of(leaf("f.mins_since_login", "gt", 90), leaf("f.mins_since_fail", "lte", 10)),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),

    # Nested counted groups under negation (5)
    case(
        "G02-09", "neg_counted",
        "If it is not the case that three things hold: the amount is 5000 Taka or less, the event was made from the customer's usual city, and the customer is salaried, hold it for the analysts as an account takeover, and keep checking the rest.",
        not_of(all_of(
            leaf("event.amount", "lte", 5000),
            leaf("txn.geo_is_home", "eq", True),
            leaf("event.customer.segment", "eq", "SALARIED"),
        )),
        out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "G02-10", "neg_counted",
        "If it is not the case that any one of these three things holds: the transfer is sent by INTERNAL, the customer is a business customer, or the payee was first paid 30 days ago or more, decline it as mule activity, and don't check any further rules.",
        not_of(any_of(
            leaf("event.rail", "eq", "INTERNAL"),
            leaf("event.customer.segment", "eq", "BUSINESS"),
            leaf("counterparty.first_seen_days", "gte", 30),
        )),
        out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "G02-11", "neg_counted",
        "If both the amount is 25000 Taka or more and it is not the case that two things come together: the customer's account age is 180 days or more, and the event was made from the customer's home city, decline it as a dormant reactivation, freeze the account, and don't check any further rules.",
        all_of(
            leaf("event.amount", "gte", 25000),
            not_of(all_of(
                leaf("event.customer.account_age_days", "gte", 180),
                leaf("txn.geo_is_home", "eq", True),
            )),
        ),
        out("DECLINE", "DORMANT_REACTIVATION", True), True,
    ),
    case(
        "G02-12", "neg_counted",
        "If all of these hold: the amount is 15000 Taka or more, and any one of these holds: it is not the case that two things hold: the transfer is sent by BEFTN, and the customer is aged 26-35, or the payee is a confirmed fraudster, hold it for the analysts as mule activity, and keep checking the rest.",
        all_of(
            leaf("event.amount", "gte", 15000),
            any_of(
                not_of(all_of(
                    leaf("event.rail", "eq", "BEFTN"),
                    leaf("event.customer.age_band", "eq", "26-35"),
                )),
                leaf("counterparty.confirmed_fraud", "eq", True),
            ),
        ),
        out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "G02-13", "neg_counted",
        "If it is not the case that either both the card was used at a point of sale and the merchant's country is \"BD\" or the amount is 500 Taka or less, hold it for the analysts as card testing, and keep checking the rest.",
        not_of(any_of(
            all_of(leaf("event.entry_mode", "eq", "POS"), leaf("event.merchant.country", "eq", "BD")),
            leaf("event.amount", "lte", 500),
        )),
        out("HOLD", "CARD_TESTING"), False,
    ),

    # Unknown facts & unsupported features (6)
    case(
        "G02-14", "unknown_facts",
        "If the customer's monthly salary cap is 200000 Taka or more, approve it with no fraud reason, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 200000), out("APPROVE", "NONE"), False,
    ),
    case(
        "G02-15", "unknown_facts",
        "If the account's overdraft limit is more than 10000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gt", 10000), out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "G02-16", "unknown_facts",
        "If the device's reputation score is less than 20, decline it as an account takeover, and don't check any further rules.",
        leaf("__UNDEFINED__", "lt", 20), out("DECLINE", "ACCOUNT_TAKEOVER"), True,
    ),
    case(
        "G02-17", "unknown_facts",
        "If the same account made 3 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 12 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 3), out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "G02-18", "unknown_facts",
        "If the same card made 2 or more earlier card payments of 250 Taka or less in the 10 minutes before this event, decline it as card testing, and don't check any further rules.",
        leaf("__UNDEFINED__", "gte", 2), out("DECLINE", "CARD_TESTING"), True,
    ),
    case(
        "G02-19", "unknown_facts",
        "If 3 or more distinct accounts sent earlier transfers to the same payee account in the 15 minutes before this event, not counting this one, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("__UNDEFINED__", "gte", 3), out("HOLD", "MULE_ACTIVITY"), False,
    ),

    # Numeric units (5)
    case(
        "G02-20", "numeric_units",
        "If the amount is equal to 3333 Taka, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.amount", "eq", 3333), out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "G02-21", "numeric_units",
        "If the amount is not equal to 9999 Taka, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.amount", "neq", 9999), out("APPROVE", "NONE"), False,
    ),
    case(
        "G02-22", "numeric_units",
        "If the customer's account age is 365 days, approve it with no fraud reason, and keep checking the rest.",
        leaf("event.customer.account_age_days", "eq", 365), out("APPROVE", "NONE"), False,
    ),
    case(
        "G02-23", "numeric_units",
        "If the amount is one of 100 Taka, 250 Taka, 500 Taka, hold it for the analysts as card testing, and keep checking the rest.",
        leaf("event.amount", "in", [100, 250, 500]), out("HOLD", "CARD_TESTING"), False,
    ),
    case(
        "G02-24", "numeric_units",
        "If the customer's available balance just before this event is 5000000001 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("account.balance", "gte", 5000000001), out("HOLD", "MULE_ACTIVITY"), False,
    ),

    # Explicit grouping keys & possessives (5)
    case(
        "G02-25", "explicit_keys",
        "If this customer's account has made 4 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 20 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.out_count_20m", "gte", 4), out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "G02-26", "explicit_keys",
        "If this customer's account made 3 or more earlier MFS cash-outs in the 10 minutes before this event, decline it as mule activity, and don't check any further rules.",
        leaf("f.cashouts_10m", "gte", 3), out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "G02-27", "explicit_keys",
        "If this customer made 4 or more earlier MFS cash-outs in the 60 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest.",
        leaf("f.cash_count_60m", "gte", 4), out("HOLD", "MULE_ACTIVITY"), False,
    ),
    case(
        "G02-28", "explicit_keys",
        "If 3 or more distinct MFS agents appear among MFS cash-outs of this account in the 90 minutes before this event, including this one, decline it as mule activity, and don't check any further rules.",
        leaf("f.agents_90m", "gte", 3), out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "G02-29", "explicit_keys",
        "If 4 or more different sender accounts transferred to the same payee account in the 30 minutes before this event, counting this transfer too, decline it as mule activity, freeze the account, and don't check any further rules.",
        leaf("f.cp_senders_30m", "gte", 4), out("DECLINE", "MULE_ACTIVITY", True), True,
    ),

    # Strict type mismatches (4)
    case(
        "G02-30", "type_mismatch",
        "If whether the payee is new equals the number 0, approve it with no fraud reason, and keep checking the rest.",
        leaf("counterparty.is_new", "eq", 0), out("APPROVE", "NONE"), False,
    ),
    case(
        "G02-31", "type_mismatch",
        "If the amount equals the string \"25000\", decline it as mule activity, and don't check any further rules.",
        leaf("event.amount", "eq", "25000"), out("DECLINE", "MULE_ACTIVITY"), True,
    ),
    case(
        "G02-32", "type_mismatch",
        "If the Dhaka hour when the event happened equals the string \"23\", hold it for the analysts as an account takeover, and keep checking the rest.",
        leaf("txn.hour", "eq", "23"), out("HOLD", "ACCOUNT_TAKEOVER"), False,
    ),
    case(
        "G02-33", "type_mismatch",
        "If the memo is none of these: the number 1, true, \"ok\", hold it for the analysts as a social engineering scam, and keep checking the rest.",
        leaf("event.memo", "not_in", [1, True, "ok"]), out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),

    # Outcome-first wording & multi-sentence (4)
    case(
        "G02-34", "outcome_first",
        "Decline it as an account takeover and freeze the account when the customer changed their device 10 minutes ago or less and the amount is 20000 Taka or more. Don't check any further rules.",
        all_of(leaf("f.mins_since_device_change", "lte", 10), leaf("event.amount", "gte", 20000)),
        out("DECLINE", "ACCOUNT_TAKEOVER", True), True,
    ),
    case(
        "G02-35", "outcome_first",
        "Hold it for the analysts as a dormant reactivation. Keep checking the rest. This happens when the customer was last active 250 days ago or more before tonight.",
        leaf("event.customer.last_active_days", "gte", 250), out("HOLD", "DORMANT_REACTIVATION"), False,
    ),
    case(
        "G02-36", "outcome_first",
        "Approve it with no fraud reason whenever the event is a bill payment and the biller category is \"GAS\". Don't check any further rules.",
        all_of(leaf("event.type", "eq", "BILL_PAY"), leaf("event.biller_category", "eq", "GAS")),
        out("APPROVE", "NONE"), True,
    ),
    case(
        "G02-37", "outcome_first",
        "Decline it as card testing. Freeze the account. Keep checking the rest. This applies when the largest amount among card payments of the same card in the 120 minutes before this event, including this one, is 80000 Taka or more.",
        leaf("f.card_max_120m", "gte", 80000), out("DECLINE", "CARD_TESTING", True), False,
    ),

    # Quoted values containing logical & decision phrases (3)
    case(
        "G02-38", "quoted_decoys",
        'If the memo is "both approve it with no fraud reason and either decline it as card testing or freeze the account", hold it for the analysts as a social engineering scam, and keep checking the rest.',
        leaf("event.memo", "eq", "both approve it with no fraud reason and either decline it as card testing or freeze the account"),
        out("HOLD", "SOCIAL_ENGINEERING_SCAM"), False,
    ),
    case(
        "G02-39", "quoted_decoys",
        'Approve it with no fraud reason when the payee\'s name contains any of these, ignoring case: "don\'t check any further rules", "three things hold: a, b, c", and don\'t check any further rules.',
        leaf("event.counterparty.name", "contains_any", ["don't check any further rules", "three things hold: a, b, c"]),
        out("APPROVE", "NONE"), True,
    ),
    case(
        "G02-40", "quoted_decoys",
        'If the memo is "টাকা পাঠান — hold it for the analysts as mule activity", decline it as a social engineering scam, freeze the account, and don\'t check any further rules.',
        leaf("event.memo", "eq", "টাকা পাঠান — hold it for the analysts as mule activity"),
        out("DECLINE", "SOCIAL_ENGINEERING_SCAM", True), True,
    ),
]


def evaluate_g02_suite() -> dict:
    exact = 0
    sem = 0
    failures = []
    for c in G02_CASES:
        exp = c["expected"]
        try:
            act = compile_single(c["text"])
        except Exception as exc:
            failures.append({"id": c["id"], "bucket": c["bucket"], "error": f"{type(exc).__name__}: {exc}"})
            continue
        is_exact = (
            exact_ast_equal(dict_to_ast(exp["when"]), act.when)
            and exp["then"]["decision"] == act.then.decision
            and exp["then"]["reason"] == act.then.reason
            and bool(exp["then"].get("freeze", False)) == bool(act.then.freeze)
            and exp["stop"] == act.stop
        )
        ok, reason = semantically_equivalent(exp, act)
        if is_exact:
            exact += 1
        if ok:
            sem += 1
        else:
            failures.append({
                "id": c["id"],
                "bucket": c["bucket"],
                "text": c["text"],
                "expected": exp,
                "actual": {
                    "when": ast_to_dict(act.when),
                    "then": {"decision": act.then.decision, "reason": act.then.reason, "freeze": act.then.freeze},
                    "stop": act.stop,
                },
                "reason": reason,
            })
    return {"total": len(G02_CASES), "exact_pass": exact, "semantic_pass": sem, "failures": failures}


@pytest.mark.parametrize("case", G02_CASES, ids=[c["id"] for c in G02_CASES])
def test_g02_fresh_rule_semantic(case: dict) -> None:
    act = compile_single(case["text"])
    ok, reason = semantically_equivalent(case["expected"], act)
    assert ok, f"[{case['id']}] {reason} | actual={ast_to_dict(act.when)} {act.then} stop={act.stop}"
