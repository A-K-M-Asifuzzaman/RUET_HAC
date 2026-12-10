"""P06.1 Nine-Dimensional Property-Based & Reference-Oracle Verification Suite.

Covers G01, G03, G04, G05, G06, G07, G08, G09 with >1,300 meaningful seeded
randomized operations verified against independent reference oracles.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import random
import time
import httpx
import pytest

from app.main import create_app
from app.models import All, Compare, CompiledRuleset, Outcome, Rule, SpokenRuleset

DHAKA = timezone(timedelta(hours=6))
BASE_TIME = datetime(2026, 12, 10, 22, 30, 0, tzinfo=DHAKA)
OUTGOING_TYPES = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
INCOMING_TYPES = {"SALARY_CREDIT", "REMITTANCE_IN"}


def ts_at(seconds: int) -> str:
    return (BASE_TIME + timedelta(seconds=seconds)).isoformat()


def dt_of(ts_iso: str) -> datetime:
    return datetime.fromisoformat(ts_iso)


def make_customer(cid: str, home_geo: str = "Dhaka", avg_out: int = 20000) -> dict:
    return {
        "id": cid,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 365,
        "last_active_days": 2,
        "avg_monthly_out": avg_out,
        "home_geo": home_geo,
    }


def make_start(
    sid: str,
    accounts: list[dict],
    rules: list[dict],
    *,
    version: str = "V1",
    hold_capacity: int = 3,
    gap_ms: int = 80,
    default: dict | None = None,
) -> dict:
    return {
        "session_id": sid,
        "seq": 1,
        "ts": ts_at(0),
        "received_at": ts_at(0),
        "type": "SESSION_START",
        "config": {
            "night_start": ts_at(0),
            "night_end": ts_at(6 * 3600),
            "hold_capacity_per_hour": hold_capacity,
            "gap_timeout_ms": gap_ms,
            "accounts": accounts,
            "rules": {
                "version": version,
                "default": default or {"decision": "APPROVE", "reason": "NONE"},
                "rules": rules,
            },
        },
    }


class StaticMapCompiler:
    def __init__(self, mapping: dict[str, CompiledRuleset]):
        self.mapping = mapping

    async def compile(self, ruleset: SpokenRuleset) -> CompiledRuleset:
        return self.mapping[ruleset["version"]]


# =============================================================================
# INDEPENDENT REFERENCE ORACLE FOR G01 (FACTS & FEATURES — 18 MARKS)
# =============================================================================


def ref_compute_facts(cur: dict, history: list[dict], balance: int, fraud_payees: set[str]) -> dict:
    """From-scratch independent reference implementation of selected high-risk features."""
    cur_ts = dt_of(cur["ts"])
    kind = cur["type"]

    def in_win(ev: dict, mins: int) -> bool:
        delta = cur_ts - dt_of(ev["ts"])
        return timedelta(0) <= delta <= timedelta(minutes=mins)

    facts: dict[str, object] = {}

    # Built-ins
    facts["account.balance"] = balance
    facts["txn.hour"] = cur_ts.hour
    facts["txn.geo_is_home"] = (cur["geo"] == cur["customer"]["home_geo"]) if "geo" in cur else None
    facts["txn.amount_pct_of_monthly_avg"] = (cur["amount"] * 100) // max(1, cur["customer"]["avg_monthly_out"])
    facts["counterparty.is_new"] = (cur["counterparty"]["first_seen"] is None) if kind == "TRANSFER" else None
    facts["counterparty.confirmed_fraud"] = (
        (cur["counterparty"]["account_id"] in fraud_payees) if kind == "TRANSFER" else None
    )

    acc = cur.get("account_id")
    cid = cur.get("customer", {}).get("id")
    card = cur.get("card_id")
    dev = cur.get("device_id")
    cp = cur.get("counterparty", {}).get("account_id")

    # f.out_count_10m (account, outgoing, 10m, excl)
    facts["f.out_count_10m"] = (
        None if acc is None else sum(1 for e in history if e["type"] in OUTGOING_TYPES and e.get("account_id") == acc and in_win(e, 10))
    )
    # f.out_sum_30m (account, outgoing, 30m, excl)
    facts["f.out_sum_30m"] = (
        None if acc is None else sum(e["amount"] for e in history if e["type"] in OUTGOING_TYPES and e.get("account_id") == acc and in_win(e, 30))
    )
    # f.out_sum_30m_inc (account, outgoing, 30m, incl)
    if acc is None:
        facts["f.out_sum_30m_inc"] = None
    else:
        total = sum(e["amount"] for e in history if e["type"] in OUTGOING_TYPES and e.get("account_id") == acc and in_win(e, 30))
        if kind in OUTGOING_TYPES:
            total += cur["amount"]
        facts["f.out_sum_30m_inc"] = total

    # f.card_max_120m (card, CARD_TXN, 120m, incl) & f.card_max_30m (card, CARD_TXN, 30m, excl)
    if card is None:
        facts["f.card_max_120m"] = None
        facts["f.card_max_30m"] = None
        facts["f.small_card_10m"] = None
    else:
        vals_120 = [e["amount"] for e in history if e["type"] == "CARD_TXN" and e.get("card_id") == card and in_win(e, 120)]
        if kind == "CARD_TXN":
            vals_120.append(cur["amount"])
        facts["f.card_max_120m"] = max(vals_120) if vals_120 else None
        vals_30 = [e["amount"] for e in history if e["type"] == "CARD_TXN" and e.get("card_id") == card and in_win(e, 30)]
        facts["f.card_max_30m"] = max(vals_30) if vals_30 else None
        facts["f.small_card_10m"] = sum(
            1 for e in history if e["type"] == "CARD_TXN" and e.get("card_id") == card and e["amount"] <= 100 and in_win(e, 10)
        )

    # f.payers_60m (payee, TRANSFER, 60m, excl) vs f.senders_to_cp_60m (payee, TRANSFER, 60m, incl)
    if cp is None:
        facts["f.payers_60m"] = None
        facts["f.senders_to_cp_60m"] = None
    else:
        exc_set = {e["account_id"] for e in history if e["type"] == "TRANSFER" and e.get("counterparty", {}).get("account_id") == cp and in_win(e, 60)}
        facts["f.payers_60m"] = len(exc_set)
        inc_set = set(exc_set)
        if kind == "TRANSFER":
            inc_set.add(cur["account_id"])
        facts["f.senders_to_cp_60m"] = len(inc_set)

    # f.devices_60m (customer, LOGIN, 60m, excl)
    facts["f.devices_60m"] = (
        None if cid is None else len({e["device_id"] for e in history if e["type"] == "LOGIN" and e.get("customer", {}).get("id") == cid and in_win(e, 60)})
    )
    # f.dev_people_60m (device, LOGIN|TRANSFER, 60m, excl)
    facts["f.dev_people_60m"] = (
        None if dev is None else len({e["customer"]["id"] for e in history if e["type"] in {"LOGIN", "TRANSFER"} and e.get("device_id") == dev and in_win(e, 60)})
    )
    # f.last_memo (account, TRANSFER, latest) — missing if latest transfer has no memo!
    if acc is None:
        facts["f.last_memo"] = None
    else:
        trs = [e for e in history if e["type"] == "TRANSFER" and e.get("account_id") == acc]
        facts["f.last_memo"] = trs[-1].get("memo") if trs else None

    # f.agents_90m (account, MFS_CASHOUT, 90m, incl)
    if acc is None:
        facts["f.agents_90m"] = None
    else:
        ags = {e["agent_id"] for e in history if e["type"] == "MFS_CASHOUT" and e.get("account_id") == acc and in_win(e, 90)}
        if kind == "MFS_CASHOUT":
            ags.add(cur["agent_id"])
        facts["f.agents_90m"] = len(ags)

    # f.out_new_sum_90m (account, TRANSFER with first_seen is None, 90m, excl)
    facts["f.out_new_sum_90m"] = (
        None if acc is None else sum(
            e["amount"] for e in history
            if e["type"] == "TRANSFER" and e.get("account_id") == acc
            and e["counterparty"]["first_seen"] is None and in_win(e, 90)
        )
    )
    return facts


def test_g01_randomized_facts_and_features_reference_oracle():
    """G01 (18 marks): 320 randomized events across 8 seeded nights vs independent reference oracle."""
    FEATURE_KEYS = [
        "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new", "counterparty.confirmed_fraud",
        "f.out_count_10m", "f.out_sum_30m", "f.out_sum_30m_inc",
        "f.card_max_120m", "f.card_max_30m", "f.small_card_10m",
        "f.payers_60m", "f.senders_to_cp_60m",
        "f.devices_60m", "f.dev_people_60m", "f.last_memo", "f.agents_90m", "f.out_new_sum_90m",
    ]
    # Rule 1 (before update): declines exact 777 to generate declined historical events
    r1_set = CompiledRuleset(
        Outcome("APPROVE", "NONE"),
        (Rule("R-DEC777", 10, True, Compare("event.amount", "eq", 777), Outcome("DECLINE", "MULE_ACTIVITY"), True),),
    )
    # Rule 2 (after update): references ALL 19 facts so every response echoes all 19!
    r2_set = CompiledRuleset(
        Outcome("APPROVE", "NONE"),
        (
            Rule("R-DEC777", 10, True, Compare("event.amount", "eq", 777), Outcome("DECLINE", "MULE_ACTIVITY"), True),
            Rule(
                "R-OBS", 20, True,
                All(tuple(Compare(k, "eq", "__NEVER_MATCH__") for k in FEATURE_KEYS)),
                Outcome("HOLD", "MULE_ACTIVITY"), False,
            ),
        ),
    )

    async def run():
        checked_vectors = 0
        for seed in range(100, 108):
            rng = random.Random(seed)
            compiler = StaticMapCompiler({"V1": r1_set, "V2": r2_set})
            app = create_app(compiler)
            sid = f"G01-SEED-{seed}"
            accounts = [
                {"account_id": f"A-{i}", "customer_id": f"C-{i}", "balance": 500000}
                for i in range(3)
            ]
            balances = {a["account_id"]: a["balance"] for a in accounts}
            history: list[dict] = []
            fraud_payees: set[str] = set()
            ru_sent = False

            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                st = make_start(sid, accounts, [{"id": "R-DEC777", "priority": 10, "enabled": True, "text": "x"}], version="V1")
                assert (await client.post("/decide", json=st)).status_code == 200
                history.append(st)

                cur_sec = 0
                for seq in range(2, 42):  # 40 events/night * 8 nights = 320 randomized events!
                    # Mix exact cutoff deltas (600s=10m, 601s=10m+1s, 1800s=30m, 1801s) with random steps
                    cur_sec += rng.choice([5, 30, 120, 300, 599, 600, 601])
                    if seq == 12:
                        ev = {
                            "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                            "type": "RULES_UPDATE",
                            "rules": {
                                "version": "V2",
                                "default": {"decision": "APPROVE", "reason": "NONE"},
                                "rules": [
                                    {"id": "R-DEC777", "priority": 10, "enabled": True, "text": "x"},
                                    {"id": "R-OBS", "priority": 20, "enabled": True, "text": "y"},
                                ],
                            },
                        }
                        ru_sent = True
                    else:
                        idx = rng.randrange(3)
                        acc_id, cust_id = f"A-{idx}", f"C-{idx}"
                        etype = rng.choice(["TRANSFER", "TRANSFER", "CARD_TXN", "MFS_CASHOUT", "BILL_PAY", "LOGIN"])
                        amt = rng.choice([50, 100, 101, 777, 5000, 15000])
                        if etype == "LOGIN":
                            ev = {
                                "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                                "type": "LOGIN", "customer": make_customer(cust_id),
                                "device_id": rng.choice(["D-1", "D-2", "D-3"]),
                                "geo": rng.choice(["Dhaka", "Sylhet"]),
                                "success": rng.choice([True, False]),
                            }
                        elif etype == "TRANSFER":
                            ev = {
                                "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                                "type": "TRANSFER", "customer": make_customer(cust_id),
                                "account_id": acc_id, "amount": amt, "rail": "NPSB",
                                "device_id": rng.choice(["D-1", "D-2", "D-3"]),
                                "geo": rng.choice(["Dhaka", "Sylhet"]),
                                "counterparty": {
                                    "account_id": rng.choice(["X-1", "X-2"]),
                                    "bank": "Bank", "name": "Payee",
                                    "first_seen": rng.choice([None, "2026-01-01"]),
                                },
                            }
                            memo_choice = rng.choice(["absent", None, "", "bonus", "rent"])
                            if memo_choice != "absent":
                                ev["memo"] = memo_choice
                        elif etype == "CARD_TXN":
                            ev = {
                                "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                                "type": "CARD_TXN", "customer": make_customer(cust_id),
                                "account_id": acc_id, "amount": amt,
                                "card_id": rng.choice(["CARD-1", "CARD-2"]),
                                "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"},
                                "entry_mode": "ONLINE",
                            }
                        elif etype == "MFS_CASHOUT":
                            ev = {
                                "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                                "type": "MFS_CASHOUT", "customer": make_customer(cust_id),
                                "account_id": acc_id, "amount": amt,
                                "agent_id": rng.choice(["AG-1", "AG-2", "AG-3"]),
                                "geo": rng.choice(["Dhaka", "Khulna"]),
                            }
                        else:
                            ev = {
                                "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                                "type": "BILL_PAY", "customer": make_customer(cust_id),
                                "account_id": acc_id, "amount": amt, "biller_category": "GAS",
                            }

                    resp = await client.post("/decide", json=ev)
                    assert resp.status_code == 200, f"seed={seed} seq={seq} status={resp.status_code}"
                    body = resp.json()
                    if ru_sent and ev["type"] in OUTGOING_TYPES:
                        expected_facts = ref_compute_facts(ev, history, balances[ev["account_id"]], fraud_payees)
                        assert body["facts"] == expected_facts, (
                            f"G01 mismatch seed={seed} seq={seq} type={ev['type']}:\n"
                            f"  expected={expected_facts}\n  actual={body['facts']}"
                        )
                        checked_vectors += 1
                    if ev["type"] in OUTGOING_TYPES and body["decision"] == "APPROVE":
                        balances[ev["account_id"]] -= ev["amount"]
                    history.append(ev)

        assert checked_vectors >= 180

    asyncio.run(run())


# =============================================================================
# G03 (CONCURRENCY — 12 MARKS) & G06 (LEDGER — 10 MARKS): RANDOMIZED ORACLE
# =============================================================================


class ReferenceLedger:
    """Independent sequential reference oracle for Night Watch banking mechanics."""

    def __init__(self, accounts: list[dict], hold_cap: int):
        self.bal = {a["account_id"]: a["balance"] for a in accounts}
        self.frozen: set[str] = set()
        self.holds: dict[int, tuple[str, int, str | None]] = {}
        self.cap = hold_cap
        self.holds_hr: Counter = Counter()
        self.transfers: dict[int, str] = {}
        self.fraud_payees: set[str] = set()

    def apply(self, ev: dict) -> dict:
        k = ev["type"]
        if k in INCOMING_TYPES:
            self.bal[ev["account_id"]] += ev["amount"]
            return {"decision": "APPROVE", "reason_codes": ["NONE"], "actions": [], "balance_after": self.bal[ev["account_id"]]}
        if k == "ANALYST_VERDICT":
            ref = ev["ref_seq"]
            h = self.holds.pop(ref, None)
            if ev["verdict"] == "FRAUD":
                if ref in self.transfers:
                    self.fraud_payees.add(self.transfers[ref])
                if h is not None:
                    self.bal[h[0]] += h[1]
            elif h is not None and h[2] is not None:
                self.bal[h[2]] += h[1]
            return {"decision": "ACK", "reason_codes": ["NONE"], "actions": []}
        if k not in OUTGOING_TYPES:
            return {"decision": "ACK", "reason_codes": ["NONE"], "actions": []}

        acc, amt = ev["account_id"], ev["amount"]
        dest = ev["counterparty"]["account_id"] if (k == "TRANSFER" and ev["rail"] == "INTERNAL") else None
        if k == "TRANSFER":
            self.transfers[ev["seq"]] = ev["counterparty"]["account_id"]

        if acc in self.frozen:
            return {"decision": "DECLINE", "reason_codes": ["ACCOUNT_FROZEN"], "actions": [], "balance_after": self.bal[acc]}
        if self.bal[acc] < amt:
            return {"decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"], "actions": [], "balance_after": self.bal[acc]}

        # Rules: confirmed_fraud -> DECLINE+FREEZE; amount >= 4000 -> HOLD; else APPROVE
        ts_dt = dt_of(ev["ts"])
        hr = (ts_dt.date(), ts_dt.hour)
        actions = []
        if k == "TRANSFER" and ev["counterparty"]["account_id"] in self.fraud_payees:
            decision, reasons = "DECLINE", ["MULE_ACTIVITY"]
            self.frozen.add(acc)
            actions = [{"type": "FREEZE", "account_id": acc}]
        elif amt >= 4000:
            if self.holds_hr[hr] >= self.cap:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            else:
                decision, reasons = "HOLD", ["MULE_ACTIVITY"]
                self.holds_hr[hr] += 1
        else:
            decision, reasons = "APPROVE", ["NONE"]

        if decision == "HOLD":
            self.bal[acc] -= amt
            self.holds[ev["seq"]] = (acc, amt, dest)
        elif decision == "APPROVE":
            self.bal[acc] -= amt
            if dest is not None:
                self.bal[dest] += amt
        assert self.bal[acc] >= 0, "Invariant violation: negative available balance!"
        return {"decision": decision, "reason_codes": reasons, "actions": actions, "balance_after": self.bal[acc]}


def test_g03_g06_randomized_concurrent_ledger_invariants():
    """G03 + G06 (22 marks): 300 randomized concurrent operations across 6 seeded nights vs reference ledger."""
    async def run():
        total_ops = 0
        for seed in range(200, 206):
            rng = random.Random(seed)
            app = create_app()
            sid = f"G03-SEED-{seed}"
            accounts = [
                {"account_id": "A-0", "customer_id": "C-0", "balance": 12000},
                {"account_id": "A-1", "customer_id": "C-1", "balance": 8000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 15000},
            ]
            rules = [
                {
                    "id": "R-CF", "priority": 10, "enabled": True,
                    "text": "If the bank's analysts have confirmed this payee as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
                },
                {
                    "id": "R-HOLD", "priority": 20, "enabled": True,
                    "text": "If the amount is 4000 Taka or more, hold it for the analysts as mule activity, and don't check any further rules.",
                },
            ]
            oracle = ReferenceLedger(accounts, hold_cap=3)
            events: list[dict] = []
            cur_sec = 0
            for seq in range(2, 52):  # 50 ops/night * 6 nights = 300 ops
                cur_sec += rng.choice([30, 120, 600])
                op = rng.choice(["TRANSFER_EXT", "TRANSFER_INT", "BILL_PAY", "SALARY", "VERDICT"])
                src = rng.randrange(3)
                if op == "SALARY":
                    ev = {
                        "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                        "type": "SALARY_CREDIT", "customer": make_customer(f"C-{src}"),
                        "account_id": f"A-{src}", "amount": rng.choice([2000, 5000]), "source": "Employer",
                    }
                elif op == "VERDICT" and seq > 3:
                    ev = {
                        "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                        "type": "ANALYST_VERDICT",
                        "ref_seq": rng.randint(2, seq - 1),
                        "verdict": rng.choice(["LEGIT", "FRAUD"]),
                    }
                elif op == "BILL_PAY":
                    ev = {
                        "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                        "type": "BILL_PAY", "customer": make_customer(f"C-{src}"),
                        "account_id": f"A-{src}", "amount": rng.choice([1500, 4500, 7000]),
                        "biller_category": "ELECTRICITY",
                    }
                else:
                    is_int = op == "TRANSFER_INT"
                    dst = (src + 1) % 3
                    ev = {
                        "session_id": sid, "seq": seq, "ts": ts_at(cur_sec), "received_at": ts_at(cur_sec),
                        "type": "TRANSFER", "customer": make_customer(f"C-{src}"),
                        "account_id": f"A-{src}", "amount": rng.choice([2000, 4000, 6000, 9000]),
                        "rail": "INTERNAL" if is_int else "NPSB",
                        "device_id": "D-1", "geo": "Dhaka",
                        "counterparty": {
                            "account_id": f"A-{dst}" if is_int else rng.choice(["X-1", "X-2"]),
                            "bank": "Byte City Bank" if is_int else "Other Bank",
                            "name": "Payee", "first_seen": "2026-01-01",
                        },
                    }
                events.append(ev)

            # Fire in concurrent shuffled waves of 10!
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                assert (await client.post("/decide", json=make_start(sid, accounts, rules, hold_capacity=3))).status_code == 200
                actual_by_seq: dict[int, dict] = {}
                for i in range(0, len(events), 10):
                    wave = list(events[i:i + 10])
                    rng.shuffle(wave)
                    resps = await asyncio.gather(*(client.post("/decide", json=e) for e in wave))
                    for e, r in zip(wave, resps):
                        assert r.status_code == 200, f"seed={seed} seq={e['seq']} status={r.status_code}"
                        actual_by_seq[e["seq"]] = r.json()

            for e in events:
                exp = oracle.apply(e)
                act = actual_by_seq[e["seq"]]
                assert act["decision"] == exp["decision"], f"seed={seed} seq={e['seq']}: {act} != {exp}"
                assert act["reason_codes"] == exp["reason_codes"], f"seed={seed} seq={e['seq']}: {act} != {exp}"
                assert act["actions"] == exp["actions"], f"seed={seed} seq={e['seq']}: {act} != {exp}"
                if "balance_after" in exp:
                    assert act["balance_after"] == exp["balance_after"], f"seed={seed} seq={e['seq']}: {act} != {exp}"
                    assert act["balance_after"] >= 0
                total_ops += 1

        assert total_ops == 300

    asyncio.run(run())


# =============================================================================
# G04 (OUT-OF-ORDER — 12 MARKS) & G07 (IDEMPOTENCY — 9 MARKS)
# =============================================================================


def test_g04_g07_randomized_ooo_permutations_gaps_and_idempotency():
    """G04 + G07 (21 marks): 250+ randomized OOO deliveries, duplicates, conflicts, delayed rules updates, and 1500ms gap."""
    async def run():
        ooo_count = 0
        dup_checks = 0
        for seed in range(300, 310):  # 10 fixed-seed permutations
            rng = random.Random(seed)
            app = create_app()
            sid = f"G04-SEED-{seed}"
            accounts = [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000}]
            r1 = [{"id": "R-1", "priority": 10, "enabled": True, "text": "If the amount is 50000 Taka or more, decline it as mule activity, and don't check any further rules."}]
            r2 = [{"id": "R-2", "priority": 10, "enabled": True, "text": "If the amount is 1000 Taka or more, decline it as card testing, and don't check any further rules."}]

            # Build seq 2..21 (seq 10 = RULES_UPDATE, seq 15 = dropped!)
            dropped_seq = 15
            evs: dict[int, dict] = {}
            for seq in range(2, 22):
                if seq == 10:
                    evs[seq] = {
                        "session_id": sid, "seq": seq, "ts": ts_at(seq * 10), "received_at": ts_at(seq * 10),
                        "type": "RULES_UPDATE",
                        "rules": {"version": "V2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": r2},
                    }
                else:
                    evs[seq] = {
                        "session_id": sid, "seq": seq, "ts": ts_at(seq * 10), "received_at": ts_at(seq * 10),
                        "type": "BILL_PAY", "customer": make_customer("C-1"),
                        "account_id": "A-1", "amount": 2000, "biller_category": "GAS",
                    }
            end_ev = {"session_id": sid, "seq": 22, "ts": ts_at(300), "received_at": ts_at(300), "type": "SESSION_END"}

            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                assert (await client.post("/decide", json=make_start(sid, accounts, r1, gap_ms=60))).status_code == 200
                # Permute seq 2..21 excluding dropped seq 15, plus 5 concurrent duplicates!
                to_send = [evs[s] for s in range(2, 22) if s != dropped_seq]
                dup_targets = rng.sample([evs[s] for s in range(2, 10)], 5)
                batch = to_send + dup_targets
                rng.shuffle(batch)
                resps = await asyncio.gather(*(client.post("/decide", json=e) for e in batch))
                ooo_count += len(batch)

                first_replies: dict[int, dict] = {}
                for e, r in zip(batch, resps):
                    assert r.status_code == 200, f"seed={seed} seq={e['seq']}"
                    b = r.json()
                    if e["seq"] in first_replies:
                        assert b == first_replies[e["seq"]], f"In-flight duplicate mismatch seed={seed} seq={e['seq']}"
                        dup_checks += 1
                    else:
                        first_replies[e["seq"]] = b

                # Verify exact state: seq 2..9 APPROVED (8 * 2000 = 16000 debited -> 84000), seq 11..14,16..21 DECLINED!
                for s in range(2, 10):
                    assert first_replies[s]["decision"] == "APPROVE"
                    assert first_replies[s]["balance_after"] == 100000 - (s - 1) * 2000
                for s in list(range(11, 15)) + list(range(16, 22)):
                    assert first_replies[s]["decision"] == "DECLINE"
                    assert first_replies[s]["balance_after"] == 84000

                # Late dropped seq 15 -> 409 STALE_SEQ
                r_late = await client.post("/decide", json=evs[dropped_seq])
                assert r_late.status_code == 409 and r_late.json() == {"error": "STALE_SEQ"}

                # End session
                assert (await client.post("/decide", json=end_ev)).status_code == 200

                # Post-RULES_UPDATE & post-SESSION_END duplicate replay + conflicting duplicate checks!
                for s in rng.sample(list(range(2, 10)) + [11, 16, 22], 10):
                    ev_orig = end_ev if s == 22 else evs[s]
                    r_dup = await client.post("/decide", json=ev_orig)
                    assert r_dup.status_code == 200
                    if s != 22:
                        assert r_dup.json() == first_replies[s]
                    dup_checks += 1
                    if s != 22:
                        ev_conflict = deepcopy(ev_orig)
                        ev_conflict["amount"] = 9999
                        r_conf = await client.post("/decide", json=ev_conflict)
                        assert r_conf.status_code == 409 and r_conf.json() == {"error": "PAYLOAD_MISMATCH"}
                        dup_checks += 1

        # Official 1500 ms gap_timeout_ms concurrent verification
        app_gap = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_gap), base_url="http://test") as client:
            assert (await client.post(
                "/decide",
                json=make_start("G04-1500MS", [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}], [], gap_ms=1500),
            )).status_code == 200
            ev3 = {"session_id": "G04-1500MS", "seq": 3, "ts": ts_at(20), "received_at": ts_at(20), "type": "BILL_PAY", "customer": make_customer("C-1"), "account_id": "A-1", "amount": 1000, "biller_category": "GAS"}
            ev4 = {"session_id": "G04-1500MS", "seq": 4, "ts": ts_at(30), "received_at": ts_at(30), "type": "BILL_PAY", "customer": make_customer("C-1"), "account_id": "A-1", "amount": 2000, "biller_category": "GAS"}
            t0 = time.perf_counter()
            r3, r4 = await asyncio.gather(client.post("/decide", json=ev3), client.post("/decide", json=ev4))
            elapsed = time.perf_counter() - t0
            assert 1.45 <= elapsed <= 3.0, f"1500ms gap took {elapsed:.3f}s"
            assert r3.status_code == 200 and r3.json()["balance_after"] == 9000
            assert r4.status_code == 200 and r4.json()["balance_after"] == 7000
            ev2 = {"session_id": "G04-1500MS", "seq": 2, "ts": ts_at(10), "received_at": ts_at(10), "type": "BILL_PAY", "customer": make_customer("C-1"), "account_id": "A-1", "amount": 500, "biller_category": "GAS"}
            r2 = await client.post("/decide", json=ev2)
            assert r2.status_code == 409 and r2.json() == {"error": "STALE_SEQ"}

        assert ooo_count >= 240
        assert dup_checks >= 160

    asyncio.run(run())


# =============================================================================
# G05 (MONETARY CONSEQUENCES — 12 MARKS)
# =============================================================================


def test_g05_monetary_consequences_exact_rule_fidelity():
    """G05 (12 marks): Verify Saved = fraud_stopped - 1.5 * legit_stopped matches exact rule engine (no ad-hoc heuristics)."""
    async def run():
        app = create_app()
        # Rule intentionally stops amount >= 20000 to new payee: catches 1 fraud (30000), misses 1 fraud (15000),
        # and stops 1 legit (25000) -> exact official Saved = 30000 - 1.5 * 25000 = -7500.0
        rules = [
            {
                "id": "R-CONSEQ", "priority": 10, "enabled": True,
                "text": "If the amount is 20000 Taka or more and it is a transfer to a payee the customer has never paid before, decline it as a social engineering scam, and don't check any further rules.",
            }
        ]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.post(
                "/decide",
                json=make_start("G05-1", [{"account_id": "A-1", "customer_id": "C-1", "balance": 200000}], rules),
            )).status_code == 200

            txs = [
                # (seq, amount, first_seen, memo, is_fraud, expected_decision)
                (2, 30000, None, "urgent scam otp", True, "DECLINE"),    # caught fraud (+30000)
                (3, 15000, None, "urgent scam otp", True, "APPROVE"),    # missed fraud (rule says >=20000; must NOT add heuristic!)
                (4, 25000, None, "wedding gift", False, "DECLINE"),      # legit stopped by exact rule (-1.5 * 25000)
                (5, 40000, "2026-01-01", "rent", False, "APPROVE"),      # legit approved
            ]
            saved_actual = 0.0
            for seq, amt, fs, memo, is_fraud, exp_dec in txs:
                ev = {
                    "session_id": "G05-1", "seq": seq, "ts": ts_at(seq * 60), "received_at": ts_at(seq * 60),
                    "type": "TRANSFER", "customer": make_customer("C-1"),
                    "account_id": "A-1", "amount": amt, "rail": "NPSB",
                    "device_id": "D-1", "geo": "Dhaka",
                    "counterparty": {"account_id": f"X-{seq}", "bank": "Bank", "name": "Payee", "first_seen": fs},
                    "memo": memo,
                }
                r = await client.post("/decide", json=ev)
                assert r.status_code == 200
                dec = r.json()["decision"]
                assert dec == exp_dec
                if dec in {"HOLD", "DECLINE"}:
                    saved_actual += amt if is_fraud else -1.5 * amt

            assert saved_actual == -7500.0

    asyncio.run(run())


# =============================================================================
# G08 (VALIDATION — 7 MARKS): 220 RANDOMIZED SCHEMA MUTATIONS
# =============================================================================


def test_g08_randomized_schema_mutation_fuzzer():
    """G08 (7 marks): 220 seeded schema mutations verified against exact official status & error codes."""
    async def run():
        rng = random.Random(808)
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.post(
                "/decide",
                json=make_start("G08-S", [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}], []),
            )).status_code == 200

            base_transfer = {
                "session_id": "G08-S", "seq": 2, "ts": ts_at(60), "received_at": ts_at(60),
                "type": "TRANSFER", "customer": make_customer("C-1"),
                "account_id": "A-1", "amount": 1000, "rail": "NPSB",
                "device_id": "D-1", "geo": "Dhaka",
                "counterparty": {"account_id": "X-1", "bank": "Bank", "name": "Payee", "first_seen": None},
            }

            mutations = 0
            # 1. Missing required top-level / nested fields (60 cases)
            req_paths = [
                ("session_id",), ("seq",), ("type",), ("ts",), ("received_at",),
                ("customer",), ("customer", "id"), ("customer", "segment"), ("customer", "age_band"),
                ("customer", "account_age_days"), ("customer", "last_active_days"),
                ("customer", "avg_monthly_out"), ("customer", "home_geo"),
                ("account_id",), ("amount",), ("rail",), ("device_id",), ("geo",),
                ("counterparty",), ("counterparty", "account_id"), ("counterparty", "bank"),
                ("counterparty", "name"), ("counterparty", "first_seen"),
            ]
            for i in range(60):
                p = req_paths[i % len(req_paths)]
                ev = deepcopy(base_transfer)
                cur = ev
                for k in p[:-1]:
                    cur = cur[k]
                if i < len(req_paths):
                    del cur[p[-1]]
                elif p == ("counterparty", "first_seen"):
                    del cur[p[-1]]  # first_seen allows null, so test omission
                else:
                    cur[p[-1]] = None
                r = await client.post("/decide", json=ev)
                assert r.status_code == 400 and r.json() == {"error": "MISSING_FIELD"}, f"i={i} p={p} got={r.status_code} {r.text}"
                mutations += 1

            # 2. Invalid field types / bool-int confusion / bad enums / bad timestamps (100 cases)
            bad_edits = [
                lambda e: e.__setitem__("seq", True),
                lambda e: e.__setitem__("seq", 0),
                lambda e: e.__setitem__("seq", -5),
                lambda e: e.__setitem__("seq", "2"),
                lambda e: e.__setitem__("amount", True),
                lambda e: e.__setitem__("amount", 0),
                lambda e: e.__setitem__("amount", -100),
                lambda e: e.__setitem__("amount", 100.5),
                lambda e: e.__setitem__("rail", "SWIFT"),
                lambda e: e.__setitem__("ts", "2026-12-10T22:31:00Z"),
                lambda e: e.__setitem__("received_at", ts_at(10)),  # received_at < ts
                lambda e: e["customer"].__setitem__("segment", "VIP"),
                lambda e: e["customer"].__setitem__("age_band", "10-17"),
                lambda e: e["customer"].__setitem__("avg_monthly_out", -1),
                lambda e: e["customer"].__setitem__("account_age_days", False),
                lambda e: e["counterparty"].__setitem__("first_seen", "2026-02-30"),
                lambda e: e.__setitem__("memo", 12345),
                lambda e: e.__setitem__("memo", False),
            ]
            for i in range(100):
                ev = deepcopy(base_transfer)
                bad_edits[i % len(bad_edits)](ev)
                r = await client.post("/decide", json=ev)
                assert r.status_code == 400 and r.json() == {"error": "INVALID_FIELD"}, f"i={i} got={r.status_code} {r.text}"
                mutations += 1

            # 3. Unknown type, unknown session, unknown source/INTERNAL accounts (40 cases)
            for i in range(10):
                ev = deepcopy(base_transfer)
                ev["type"] = f"BOGUS_{i}"
                r = await client.post("/decide", json=ev)
                assert r.status_code == 400 and r.json() == {"error": "UNKNOWN_TYPE"}
                mutations += 1
            for i in range(10):
                ev = deepcopy(base_transfer)
                ev["session_id"] = f"NO-SUCH-{i}"
                r = await client.post("/decide", json=ev)
                assert r.status_code == 400 and r.json() == {"error": "UNKNOWN_SESSION"}
                mutations += 1
            for i in range(20):
                ev = deepcopy(base_transfer)
                if i % 2 == 0:
                    ev["account_id"] = f"A-MISSING-{i}"
                else:
                    ev["rail"] = "INTERNAL"
                    ev["counterparty"]["account_id"] = f"A-MISSING-DEST-{i}"
                r = await client.post("/decide", json=ev)
                assert r.status_code == 400 and r.json() == {"error": "UNKNOWN_ACCOUNT"}
                mutations += 1

            # 4. Valid events with extra unlisted fields (20 cases) — MUST succeed & seq 2 wasn't consumed by invalid events!
            for seq_off in range(20):
                ev = deepcopy(base_transfer)
                ev["seq"] = 2 + seq_off
                ev["ts"] = ts_at(60 + seq_off * 10)
                ev["received_at"] = ts_at(60 + seq_off * 10)
                ev[f"extra_unlisted_{seq_off}"] = {"nested": rng.randint(1, 999)}
                r = await client.post("/decide", json=ev)
                assert r.status_code == 200 and r.json()["balance_after"] == 50000 - (seq_off + 1) * 1000
                mutations += 1

            assert mutations == 220

    asyncio.run(run())


# =============================================================================
# G09 (ISOLATION — 6 MARKS): 10 CONCURRENT SESSIONS SHARING ALL IDS (200 OPS)
# =============================================================================


def test_g09_10_concurrent_sessions_sharing_identical_ids():
    """G09 (6 marks): 10 concurrent sessions sharing A-SHARED, C-SHARED, R-SHARED, seq=1..20 (200 ops)."""
    async def run():
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            async def run_night(idx: int) -> None:
                sid = f"G09-S-{idx}"
                open_bal = 20000 + idx * 5000
                # Even sessions freeze on amount >= 3000; odd sessions approve everything!
                rules = [
                    {
                        "id": "R-SHARED", "priority": 10, "enabled": True,
                        "text": (
                            "If the amount is 3000 Taka or more, decline it as an account takeover, freeze the account, and don't check any further rules."
                            if idx % 2 == 0 else
                            "If the amount is 999999 Taka or more, decline it as mule activity, and don't check any further rules."
                        ),
                    }
                ]
                assert (await client.post(
                    "/decide",
                    json=make_start(sid, [{"account_id": "A-SHARED", "customer_id": "C-SHARED", "balance": open_bal}], rules),
                )).status_code == 200

                # Fire seq 2..19 concurrently (18 transfers of 3000 for seq 2, then 1000 for seq 3..19) + SESSION_END
                evs = []
                for seq in range(2, 20):
                    amt = 3000 if seq == 2 else 1000
                    evs.append({
                        "session_id": sid, "seq": seq, "ts": ts_at(seq * 10), "received_at": ts_at(seq * 10),
                        "type": "TRANSFER", "customer": make_customer("C-SHARED"),
                        "account_id": "A-SHARED", "amount": amt, "rail": "NPSB",
                        "device_id": "D-SHARED", "geo": "Dhaka",
                        "counterparty": {"account_id": "X-SHARED", "bank": "Bank", "name": "Payee", "first_seen": None},
                    })
                resps = await asyncio.gather(*(client.post("/decide", json=e) for e in evs))
                for seq, r in zip(range(2, 20), resps):
                    b = r.json()
                    if idx % 2 == 0:
                        assert b["decision"] == "DECLINE"
                        assert b["balance_after"] == open_bal
                        if seq == 2:
                            assert b["actions"] == [{"type": "FREEZE", "account_id": "A-SHARED"}]
                        else:
                            assert b["reason_codes"] == ["ACCOUNT_FROZEN"]
                    else:
                        assert b["decision"] == "APPROVE"
                        expected_spent = 3000 + (seq - 2) * 1000
                        assert b["balance_after"] == open_bal - expected_spent
                # seq 20: SESSION_END
                r_end = await client.post("/decide", json={"session_id": sid, "seq": 20, "ts": ts_at(500), "received_at": ts_at(500), "type": "SESSION_END"})
                assert r_end.status_code == 200

            await asyncio.gather(*(run_night(i) for i in range(10)))

    asyncio.run(run())
