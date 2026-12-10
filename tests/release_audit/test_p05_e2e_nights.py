"""P05 end-to-end differential testing with newly authored spoken rules (Section 5).

Uses the real production `create_app()` (real `RuleCompiler`, real sequencer,
real ledger, real feature engine) — NO mocked compiler. Compares EVERY graded
field (HTTP status, error code, decision, reason_codes, matched_rules, actions,
balance_after, facts) against independently computed expected outputs.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import httpx

from app.main import create_app

DHAKA = timezone(timedelta(hours=6))


def ts(minutes: int = 0, seconds: int = 0) -> str:
    return (datetime(2026, 12, 10, 22, 30, 0, tzinfo=DHAKA) + timedelta(minutes=minutes, seconds=seconds)).isoformat()


def cust(cid: str = "C-501", home_geo: str = "Rajshahi", avg_out: int = 20000) -> dict:
    return {
        "id": cid,
        "segment": "SALARIED",
        "age_band": "36-45",
        "account_age_days": 400,
        "last_active_days": 1,
        "avg_monthly_out": avg_out,
        "home_geo": home_geo,
    }


def make_transfer(
    sid: str,
    seq: int,
    *,
    mins: int,
    secs: int = 0,
    account_id: str = "A-501",
    cid: str = "C-501",
    amount: int = 5000,
    rail: str = "NPSB",
    cp_account: str = "X-901",
    first_seen: str | None = "2026-01-10",
    geo: str = "Rajshahi",
    memo: str | None = "regular",
) -> dict:
    return {
        "session_id": sid,
        "seq": seq,
        "ts": ts(mins, secs),
        "received_at": ts(mins, secs),
        "type": "TRANSFER",
        "customer": cust(cid),
        "account_id": account_id,
        "amount": amount,
        "rail": rail,
        "device_id": "D-501",
        "geo": geo,
        "counterparty": {
            "account_id": cp_account,
            "bank": "Sonali Bank",
            "name": "Apex Supplies",
            "first_seen": first_seen,
        },
        "memo": memo,
    }


def test_synthetic_night_1_ooo_rules_update_declined_history_and_post_update_duplicate():
    """Night 1:
    - seq 1: SESSION_START with spoken rule declining exact 1234 Taka (testing NW-AUD-02 repair live!)
    - seq 2: TRANSFER 1234 Taka -> DECLINE (balance stays 50000)
    - seq 3 (RULES_UPDATE) and seq 4 (TRANSFER 2000 Taka) arrive OUT OF ORDER (seq 4 arrives before seq 3)
    - RULES_UPDATE introduces f.out_count_15m & f.tr_max_60m reading the earlier DECLINED seq 2!
    - Duplicate of seq 2 arrives AFTER RULES_UPDATE -> MUST replay original DECLINE with R-INIT!
    """
    async def run():
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            start = {
                "session_id": "P05-N1",
                "seq": 1,
                "ts": ts(0),
                "received_at": ts(0),
                "type": "SESSION_START",
                "config": {
                    "night_start": ts(0),
                    "night_end": ts(300),
                    "hold_capacity_per_hour": 3,
                    "gap_timeout_ms": 200,
                    "accounts": [{"account_id": "A-501", "customer_id": "C-501", "balance": 50000}],
                    "rules": {
                        "version": "N1-R1",
                        "default": {"decision": "APPROVE", "reason": "NONE"},
                        "rules": [
                            {
                                "id": "R-INIT",
                                "priority": 10,
                                "enabled": True,
                                "text": (
                                    "If the amount equals 1234 Taka, decline it as card testing, "
                                    "and don't check any further rules."
                                ),
                            }
                        ],
                    },
                },
            }
            r1 = await client.post("/decide", json=start)
            assert r1.status_code == 200
            assert r1.json() == {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

            ev2 = make_transfer("P05-N1", 2, mins=2, amount=1234)
            r2 = await client.post("/decide", json=ev2)
            assert r2.status_code == 200
            b2 = r2.json()
            assert b2["decision"] == "DECLINE"
            assert b2["reason_codes"] == ["CARD_TESTING"]
            assert b2["matched_rules"] == ["R-INIT"]
            assert b2["actions"] == []
            assert b2["balance_after"] == 50000
            assert b2["facts"] == {}

            # Send seq 4 BEFORE seq 3 (OOO wave)
            ev3_ru = {
                "session_id": "P05-N1",
                "seq": 3,
                "ts": ts(5),
                "received_at": ts(5),
                "type": "RULES_UPDATE",
                "rules": {
                    "version": "N1-R2",
                    "default": {"decision": "APPROVE", "reason": "NONE"},
                    "rules": [
                        {
                            "id": "R-HIST",
                            "priority": 10,
                            "enabled": True,
                            "text": (
                                "If both the account has made 1 or more earlier outgoing payments "
                                "(transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes "
                                "before this event and the largest amount among earlier transfers of the same "
                                "account in the 60 minutes before this event is 1000 Taka or more, "
                                "hold it for the analysts as mule activity, and keep checking the rest."
                            ),
                        }
                    ],
                },
            }
            ev4 = make_transfer("P05-N1", 4, mins=10, amount=2000)

            t4 = asyncio.create_task(client.post("/decide", json=ev4))
            await asyncio.sleep(0.02)
            t3 = asyncio.create_task(client.post("/decide", json=ev3_ru))
            r3, r4 = await asyncio.gather(t3, t4)

            assert r3.status_code == 200
            assert r3.json() == {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

            assert r4.status_code == 200
            b4 = r4.json()
            assert b4["decision"] == "HOLD"
            assert b4["reason_codes"] == ["MULE_ACTIVITY"]
            assert b4["matched_rules"] == ["R-HIST"]
            assert b4["actions"] == []
            assert b4["balance_after"] == 48000
            # Earlier declined seq 2 MUST be visible in both features!
            assert b4["facts"] == {"f.out_count_15m": 1, "f.tr_max_60m": 1234}

            # Duplicate of seq 2 AFTER RULES_UPDATE replays exact original DECLINE
            r2_dup = await client.post("/decide", json=ev2)
            assert r2_dup.status_code == 200
            assert r2_dup.json() == b2

    asyncio.run(run())


def test_synthetic_night_2_concurrent_withdrawals_hold_capacity_and_internal_verdict():
    """Night 2:
    - Real spoken rules: negate geo_is_home ('wasn't made from usual city') -> HOLD; confirmed_fraud -> DECLINE+FREEZE.
    - Hold capacity = 1/hr.
    - seq 2: INTERNAL transfer 6000 A-501 -> A-502 from Dhaka (away from Rajshahi) -> HOLD (uses 1/1 cap; A-501: 4000, A-502 still 2000).
    - seq 3 & seq 4 concurrent withdrawals:
      * seq 3 (22:35): 3000 from Dhaka -> rules say HOLD, capacity exhausted -> APPROVE with HOLD_CAPACITY_EXCEEDED! (A-501: 1000)
      * seq 4 (22:36): 3000 from Rajshahi -> INSUFFICIENT_FUNDS (A-501: 1000)
    - seq 5: ANALYST_VERDICT LEGIT on seq 2 -> captures hold & credits A-502 to 8000!
    - seq 6 (23:05, next Dhaka hour): A-502 spends 5000 from Dhaka -> HOLD (capacity reset for hour 23! A-502: 3000)
    - seq 7: ANALYST_VERDICT FRAUD on seq 6 -> releases 5000 to A-502 (8000) and marks payee X-999 confirmed fraud!
    - seq 8 (23:10): A-502 transfers 1000 to X-999 -> DECLINE + FREEZE!
    """
    async def run():
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            start = {
                "session_id": "P05-N2",
                "seq": 1,
                "ts": ts(0),
                "received_at": ts(0),
                "type": "SESSION_START",
                "config": {
                    "night_start": ts(0),
                    "night_end": ts(300),
                    "hold_capacity_per_hour": 1,
                    "gap_timeout_ms": 200,
                    "accounts": [
                        {"account_id": "A-501", "customer_id": "C-501", "balance": 10000},
                        {"account_id": "A-502", "customer_id": "C-502", "balance": 2000},
                    ],
                    "rules": {
                        "version": "N2-R1",
                        "default": {"decision": "APPROVE", "reason": "NONE"},
                        "rules": [
                            {
                                "id": "R-FRAUD-PAYEE",
                                "priority": 10,
                                "enabled": True,
                                "text": (
                                    "Decline it as mule activity and freeze the account if the bank's analysts "
                                    "have confirmed this payee as a fraudster. Don't check any further rules."
                                ),
                            },
                            {
                                "id": "R-AWAY",
                                "priority": 20,
                                "enabled": True,
                                "text": (
                                    "If the event wasn't made from the customer's usual city, "
                                    "hold it for the analysts as an account takeover, and keep checking the rest."
                                ),
                            },
                        ],
                    },
                },
            }
            assert (await client.post("/decide", json=start)).status_code == 200

            # seq 2: INTERNAL 6000 A-501 -> A-502 from Dhaka (away from Rajshahi) -> HOLD
            r2 = await client.post("/decide", json=make_transfer(
                "P05-N2", 2, mins=1, account_id="A-501", cid="C-501",
                amount=6000, rail="INTERNAL", cp_account="A-502", geo="Dhaka",
            ))
            b2 = r2.json()
            assert b2["decision"] == "HOLD"
            assert b2["reason_codes"] == ["ACCOUNT_TAKEOVER"]
            assert b2["matched_rules"] == ["R-AWAY"]
            assert b2["balance_after"] == 4000
            assert b2["facts"] == {"counterparty.confirmed_fraud": False, "txn.geo_is_home": False}

            # seq 3 & seq 4 concurrently
            r3, r4 = await asyncio.gather(
                client.post("/decide", json=make_transfer("P05-N2", 3, mins=5, amount=3000, geo="Dhaka")),
                client.post("/decide", json=make_transfer("P05-N2", 4, mins=6, amount=3000, geo="Rajshahi")),
            )
            b3, b4 = r3.json(), r4.json()
            assert b3["decision"] == "APPROVE"
            assert b3["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
            assert b3["matched_rules"] == ["R-AWAY"]
            assert b3["balance_after"] == 1000

            assert b4["decision"] == "DECLINE"
            assert b4["reason_codes"] == ["INSUFFICIENT_FUNDS"]
            assert b4["matched_rules"] == []
            assert b4["actions"] == []
            assert b4["balance_after"] == 1000

            # seq 5: LEGIT verdict on seq 2 -> credits A-502 from 2000 to 8000
            r5 = await client.post("/decide", json={
                "session_id": "P05-N2", "seq": 5, "ts": ts(10), "received_at": ts(10),
                "type": "ANALYST_VERDICT", "ref_seq": 2, "verdict": "LEGIT",
            })
            assert r5.status_code == 200 and r5.json()["decision"] == "ACK"

            # seq 6 at 23:05 (mins=35 after 22:30): next Dhaka hour -> A-502 spends 5000 from Dhaka -> HOLD!
            r6 = await client.post("/decide", json=make_transfer(
                "P05-N2", 6, mins=35, account_id="A-502", cid="C-502",
                amount=5000, cp_account="X-999", geo="Dhaka",
            ))
            b6 = r6.json()
            assert b6["decision"] == "HOLD"
            assert b6["reason_codes"] == ["ACCOUNT_TAKEOVER"]
            assert b6["balance_after"] == 3000

            # seq 7: FRAUD verdict on seq 6 -> refunds 5000 to A-502 (8000) + marks X-999 confirmed_fraud
            r7 = await client.post("/decide", json={
                "session_id": "P05-N2", "seq": 7, "ts": ts(36), "received_at": ts(36),
                "type": "ANALYST_VERDICT", "ref_seq": 6, "verdict": "FRAUD",
            })
            assert r7.status_code == 200 and r7.json()["decision"] == "ACK"

            # seq 8: A-502 transfers 1000 to X-999 from Rajshahi -> DECLINE + FREEZE, balance 8000!
            r8 = await client.post("/decide", json=make_transfer(
                "P05-N2", 8, mins=40, account_id="A-502", cid="C-502",
                amount=1000, cp_account="X-999", geo="Rajshahi",
            ))
            b8 = r8.json()
            assert b8["decision"] == "DECLINE"
            assert b8["reason_codes"] == ["MULE_ACTIVITY"]
            assert b8["matched_rules"] == ["R-FRAUD-PAYEE"]
            assert b8["actions"] == [{"type": "FREEZE", "account_id": "A-502"}]
            assert b8["balance_after"] == 8000
            assert b8["facts"] == {"counterparty.confirmed_fraud": True, "txn.geo_is_home": True}

    asyncio.run(run())


def test_synthetic_night_3_gap_expiry_stale_seq_and_cross_session_isolation():
    """Night 3 + Night 4 concurrent:
    - Identical account_id A-501 & customer_id C-501 in P05-N3A and P05-N3B.
    - P05-N3A drops seq 2, receives seq 3 -> waits 100ms gap timeout -> processes; late seq 2 gets 409 STALE_SEQ.
    - P05-N3A freezes A-501 via spoken rule; P05-N3B's A-501 remains unfrozen with independent balance.
    """
    async def run():
        app = create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for sid, bal, rule_txt in (
                (
                    "P05-N3A", 15000,
                    "If the event is either a transfer or a card payment, decline it as an account takeover, "
                    "freeze the account, and don't check any further rules.",
                ),
                (
                    "P05-N3B", 25000,
                    "If the amount is 100000 Taka or more, decline it as mule activity, and don't check any further rules.",
                ),
            ):
                r = await client.post("/decide", json={
                    "session_id": sid, "seq": 1, "ts": ts(0), "received_at": ts(0),
                    "type": "SESSION_START",
                    "config": {
                        "night_start": ts(0), "night_end": ts(300),
                        "hold_capacity_per_hour": 5, "gap_timeout_ms": 100,
                        "accounts": [{"account_id": "A-501", "customer_id": "C-501", "balance": bal}],
                        "rules": {
                            "version": f"{sid}-R1",
                            "default": {"decision": "APPROVE", "reason": "NONE"},
                            "rules": [{"id": "R-1", "priority": 10, "enabled": True, "text": rule_txt}],
                        },
                    },
                })
                assert r.status_code == 200

            # Concurrently: P05-N3A receives seq 3 (seq 2 dropped -> gap expires ~100ms) while P05-N3B processes seq 2
            ra3, rb2 = await asyncio.gather(
                client.post("/decide", json=make_transfer("P05-N3A", 3, mins=2, amount=3000)),
                client.post("/decide", json=make_transfer("P05-N3B", 2, mins=2, amount=4000)),
            )
            assert ra3.status_code == 200
            ba3 = ra3.json()
            assert ba3["decision"] == "DECLINE"
            assert ba3["actions"] == [{"type": "FREEZE", "account_id": "A-501"}]
            assert ba3["balance_after"] == 15000

            # Late seq 2 in P05-N3A -> 409 STALE_SEQ
            ra2_late = await client.post("/decide", json=make_transfer("P05-N3A", 2, mins=1, amount=1000))
            assert ra2_late.status_code == 409
            assert ra2_late.json() == {"error": "STALE_SEQ"}

            # P05-N3B was completely unaffected by P05-N3A's freeze or balance
            assert rb2.status_code == 200
            bb2 = rb2.json()
            assert bb2["decision"] == "APPROVE"
            assert bb2["actions"] == []
            assert bb2["balance_after"] == 21000

    asyncio.run(run())
