"""Independent deterministic backend audit (P03 — Section 6).

Tests highest-risk banking, ledger, session sequencing, validation, and
facts/features behaviors directly against official Problem Statement and Rule
Language semantics via the HTTP API and injected Compiler.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import httpx
import pytest

from app.compiler import CompilationError, Compiler
from app.main import create_app
from app.models import All, AnyOf, Compare, CompiledRuleset, Not, Outcome, Rule, SpokenRuleset

DHAKA = timezone(timedelta(hours=6))


def ts_str(minutes_offset: int = 0, seconds_offset: int = 0) -> str:
    base = datetime(2026, 12, 10, 22, 30, 0, tzinfo=DHAKA)
    dt = base + timedelta(minutes=minutes_offset, seconds=seconds_offset)
    return dt.isoformat()


def customer(cid: str = "C-1", home_geo: str = "Dhaka", avg_out: int = 20000) -> dict:
    return {
        "id": cid,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 365,
        "last_active_days": 2,
        "avg_monthly_out": avg_out,
        "home_geo": home_geo,
    }


def session_start(
    sid: str,
    accounts: list[dict],
    rules: list[dict] | None = None,
    hold_capacity: int = 2,
    gap_timeout_ms: int = 120,
    version: str = "R-1",
    default: dict | None = None,
) -> dict:
    return {
        "session_id": sid,
        "seq": 1,
        "ts": ts_str(0),
        "received_at": ts_str(0),
        "type": "SESSION_START",
        "config": {
            "night_start": ts_str(0),
            "night_end": ts_str(330),
            "hold_capacity_per_hour": hold_capacity,
            "gap_timeout_ms": gap_timeout_ms,
            "accounts": accounts,
            "rules": {
                "version": version,
                "default": default or {"decision": "APPROVE", "reason": "NONE"},
                "rules": rules or [],
            },
        },
    }


def transfer(
    sid: str,
    seq: int,
    *,
    mins: int = 1,
    secs: int = 0,
    account_id: str = "A-1",
    cid: str = "C-1",
    amount: int = 1000,
    rail: str = "NPSB",
    cp_account: str = "X-1",
    first_seen: str | None = "2026-01-01",
    device_id: str = "D-1",
    geo: str = "Dhaka",
    memo: str | None = "test",
    include_memo: bool = True,
) -> dict:
    ev = {
        "session_id": sid,
        "seq": seq,
        "ts": ts_str(mins, secs),
        "received_at": ts_str(mins, secs),
        "type": "TRANSFER",
        "customer": customer(cid),
        "account_id": account_id,
        "amount": amount,
        "rail": rail,
        "device_id": device_id,
        "geo": geo,
        "counterparty": {
            "account_id": cp_account,
            "bank": "Test Bank",
            "name": "Payee",
            "first_seen": first_seen,
        },
    }
    if include_memo:
        ev["memo"] = memo
    return ev


class MapCompiler:
    """Deterministic injected Compiler keyed by version string."""

    def __init__(self, mapping: dict[str, CompiledRuleset | Exception]):
        self.mapping = mapping

    async def compile(self, ruleset: SpokenRuleset) -> CompiledRuleset:
        entry = self.mapping[ruleset["version"]]
        if isinstance(entry, Exception):
            raise entry
        return entry


# =============================================================================
# 1. LEDGER AUDIT
# =============================================================================


class TestLedgerAudit:
    def test_simultaneous_withdrawals_exceeding_available_balance(self):
        async def run():
            app = create_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                r = await client.post(
                    "/decide",
                    json=session_start("L-1", [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}]),
                )
                assert r.status_code == 200
                # Fire 5 concurrent withdrawals of 3000 each (total 15000 > 10000 balance)
                reqs = [
                    client.post("/decide", json=transfer("L-1", seq, mins=seq, amount=3000))
                    for seq in range(2, 7)
                ]
                resps = await asyncio.gather(*reqs)
                decisions = [resp.json()["decision"] for resp in resps]
                balances = [resp.json()["balance_after"] for resp in resps]
                reasons = [resp.json()["reason_codes"] for resp in resps]
                assert decisions == ["APPROVE", "APPROVE", "APPROVE", "DECLINE", "DECLINE"]
                assert balances == [7000, 4000, 1000, 1000, 1000]
                assert reasons[3] == ["INSUFFICIENT_FUNDS"]
                assert reasons[4] == ["INSUFFICIENT_FUNDS"]

        asyncio.run(run())

    def test_hold_followed_by_legit_and_fraud_and_repeated_verdicts_and_internal_conservation(self):
        async def run():
            compiler = MapCompiler({
                "R-HOLD": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (
                        Rule(
                            "R-1", 10, True,
                            Compare("event.amount", "gte", 4000),
                            Outcome("HOLD", "MULE_ACTIVITY"),
                            True,
                        ),
                    ),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                accounts = [
                    {"account_id": "A-1", "customer_id": "C-1", "balance": 10000},
                    {"account_id": "A-2", "customer_id": "C-2", "balance": 5000},
                ]
                assert (await client.post(
                    "/decide",
                    json=session_start(
                        "L-2", accounts,
                        rules=[{"id": "R-1", "priority": 10, "enabled": True, "text": "hold"}],
                        version="R-HOLD", hold_capacity=5,
                    ),
                )).status_code == 200

                # seq 2: INTERNAL transfer 4000 A-1 -> A-2 -> HOLD (A-1: 6000, A-2 still 5000)
                r2 = await client.post("/decide", json=transfer("L-2", 2, mins=1, amount=4000, rail="INTERNAL", cp_account="A-2"))
                assert r2.json()["decision"] == "HOLD"
                assert r2.json()["balance_after"] == 6000

                # seq 3: Check A-2 cannot spend uncaptured held funds (A-2 balance is still 5000, tries 6000)
                r3 = await client.post("/decide", json=transfer("L-2", 3, mins=2, account_id="A-2", cid="C-2", amount=6000))
                assert r3.json()["decision"] == "DECLINE"
                assert r3.json()["reason_codes"] == ["INSUFFICIENT_FUNDS"]
                assert r3.json()["balance_after"] == 5000

                # seq 4: ANALYST_VERDICT LEGIT on seq 2 -> captures A-1 (no second debit) and credits A-2 to 9000
                r4 = await client.post("/decide", json={
                    "session_id": "L-2", "seq": 4, "ts": ts_str(3), "received_at": ts_str(3),
                    "type": "ANALYST_VERDICT", "ref_seq": 2, "verdict": "LEGIT",
                })
                assert r4.json()["decision"] == "ACK"

                # seq 5: Repeated LEGIT verdict on seq 2 -> MUST NOT credit A-2 twice!
                r5 = await client.post("/decide", json={
                    "session_id": "L-2", "seq": 5, "ts": ts_str(4), "received_at": ts_str(4),
                    "type": "ANALYST_VERDICT", "ref_seq": 2, "verdict": "LEGIT",
                })
                assert r5.json()["decision"] == "ACK"

                # seq 6: Repeated FRAUD verdict on already-resolved seq 2 -> MUST NOT refund A-1!
                # (Still marks payee A-2 as confirmed fraud per §10.4!)
                r6 = await client.post("/decide", json={
                    "session_id": "L-2", "seq": 6, "ts": ts_str(5), "received_at": ts_str(5),
                    "type": "ANALYST_VERDICT", "ref_seq": 2, "verdict": "FRAUD",
                })
                assert r6.json()["decision"] == "ACK"

                # seq 7: A-2 spends 3000 -> approved, balance_after should be 9000 - 3000 = 6000 (proves no double credit)
                r7 = await client.post("/decide", json=transfer("L-2", 7, mins=6, account_id="A-2", cid="C-2", amount=3000))
                assert r7.json()["decision"] == "APPROVE"
                assert r7.json()["balance_after"] == 6000

                # seq 8: A-1 held transfer 5000 -> A-1 balance_after = 1000 (proves no refund from seq 6)
                r8 = await client.post("/decide", json=transfer("L-2", 8, mins=7, amount=5000, cp_account="X-FRAUD"))
                assert r8.json()["decision"] == "HOLD"
                assert r8.json()["balance_after"] == 1000

                # seq 9: FRAUD verdict on seq 8 -> releases 5000 back to A-1 (balance = 6000)
                r9 = await client.post("/decide", json={
                    "session_id": "L-2", "seq": 9, "ts": ts_str(8), "received_at": ts_str(8),
                    "type": "ANALYST_VERDICT", "ref_seq": 8, "verdict": "FRAUD",
                })
                assert r9.json()["decision"] == "ACK"

                # seq 10: Repeated FRAUD verdict on seq 8 -> MUST NOT refund A-1 twice!
                await client.post("/decide", json={
                    "session_id": "L-2", "seq": 10, "ts": ts_str(9), "received_at": ts_str(9),
                    "type": "ANALYST_VERDICT", "ref_seq": 8, "verdict": "FRAUD",
                })

                # seq 11: A-1 spends 1000 -> balance_after must be 5000 (6000 - 1000)
                r11 = await client.post("/decide", json=transfer("L-2", 11, mins=10, amount=1000, cp_account="X-OK"))
                assert r11.json()["decision"] == "APPROVE"
                assert r11.json()["balance_after"] == 5000

        asyncio.run(run())

    def test_fraud_verdict_on_non_held_transfer_marks_confirmed_fraud_and_no_money_effect(self):
        async def run():
            compiler = MapCompiler({
                "R-CF": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (
                        Rule(
                            "R-CF", 10, True,
                            Compare("counterparty.confirmed_fraud", "eq", True),
                            Outcome("DECLINE", "MULE_ACTIVITY", freeze=True),
                            True,
                        ),
                    ),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start(
                        "L-3", [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}],
                        rules=[{"id": "R-CF", "priority": 10, "enabled": True, "text": "cf"}],
                        version="R-CF",
                    ),
                )
                # seq 2: Approved transfer to X-BAD (not held)
                r2 = await client.post("/decide", json=transfer("L-3", 2, mins=1, amount=2000, cp_account="X-BAD"))
                assert r2.json()["decision"] == "APPROVE"
                assert r2.json()["balance_after"] == 8000
                assert r2.json()["facts"] == {"counterparty.confirmed_fraud": False}

                # seq 3: FRAUD verdict on seq 2 (not held -> no refund, but marks X-BAD confirmed fraud)
                await client.post("/decide", json={
                    "session_id": "L-3", "seq": 3, "ts": ts_str(2), "received_at": ts_str(2),
                    "type": "ANALYST_VERDICT", "ref_seq": 2, "verdict": "FRAUD",
                })

                # seq 4: Future transfer to X-BAD sees confirmed_fraud=True -> DECLINE + FREEZE, balance stays 8000
                r4 = await client.post("/decide", json=transfer("L-3", 4, mins=3, amount=1000, cp_account="X-BAD"))
                assert r4.json()["decision"] == "DECLINE"
                assert r4.json()["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
                assert r4.json()["balance_after"] == 8000
                assert r4.json()["facts"] == {"counterparty.confirmed_fraud": True}

                # seq 5: Frozen account STILL receives incoming funds (SALARY_CREDIT)
                r5 = await client.post("/decide", json={
                    "session_id": "L-3", "seq": 5, "ts": ts_str(4), "received_at": ts_str(4),
                    "type": "SALARY_CREDIT", "customer": customer("C-1"),
                    "account_id": "A-1", "amount": 5000, "source": "ByteTech",
                })
                assert r5.json()["decision"] == "APPROVE"
                assert r5.json()["reason_codes"] == ["NONE"]
                assert r5.json()["balance_after"] == 13000

                # seq 6: Frozen account STILL declines outgoing even with sufficient balance
                r6 = await client.post("/decide", json=transfer("L-3", 6, mins=5, amount=100, cp_account="X-GOOD"))
                assert r6.json()["decision"] == "DECLINE"
                assert r6.json()["reason_codes"] == ["ACCOUNT_FROZEN"]
                assert r6.json()["matched_rules"] == []
                assert r6.json()["actions"] == []
                assert r6.json()["balance_after"] == 13000

        asyncio.run(run())

    def test_hold_capacity_exhaustion_not_restored_on_verdict_and_resets_next_hour(self):
        async def run():
            compiler = MapCompiler({
                "R-H": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (
                        Rule("R-H", 10, True, Compare("event.amount", "gte", 100), Outcome("HOLD", "MULE_ACTIVITY"), True),
                    ),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start(
                        "L-4", [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                        rules=[{"id": "R-H", "priority": 10, "enabled": True, "text": "hold"}],
                        version="R-H", hold_capacity=1,
                    ),
                )
                # seq 2 (22:31): uses 1/1 capacity -> HOLD
                r2 = await client.post("/decide", json=transfer("L-4", 2, mins=1, amount=1000))
                assert r2.json()["decision"] == "HOLD"

                # seq 3 (22:32): FRAUD verdict resolves seq 2 -> capacity MUST NOT be restored!
                await client.post("/decide", json={
                    "session_id": "L-4", "seq": 3, "ts": ts_str(2), "received_at": ts_str(2),
                    "type": "ANALYST_VERDICT", "ref_seq": 2, "verdict": "FRAUD",
                })

                # seq 4 (22:59): same Dhaka hour 22 -> HOLD_CAPACITY_EXCEEDED -> APPROVE, matched_rules preserved!
                r4 = await client.post("/decide", json=transfer("L-4", 4, mins=29, amount=1000))
                assert r4.json()["decision"] == "APPROVE"
                assert r4.json()["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
                assert r4.json()["matched_rules"] == ["R-H"]

                # seq 5 (23:00): next Dhaka hour 23 -> capacity resets -> HOLD!
                r5 = await client.post("/decide", json=transfer("L-4", 5, mins=30, amount=1000))
                assert r5.json()["decision"] == "HOLD"
                assert r5.json()["reason_codes"] == ["MULE_ACTIVITY"]

        asyncio.run(run())


# =============================================================================
# 2. SESSION ORDERING, CONCURRENCY, IDEMPOTENCY & ISOLATION AUDIT
# =============================================================================


class TestSessionOrderingAudit:
    def test_burst_of_30_requests_and_interleaved_sessions_with_identical_ids(self):
        async def run():
            app = create_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                # Two sessions sharing IDENTICAL account_id A-1 and customer_id C-1
                for sid, bal in (("S-ISO-A", 100000), ("S-ISO-B", 5000)):
                    r = await client.post(
                        "/decide",
                        json=session_start(sid, [{"account_id": "A-1", "customer_id": "C-1", "balance": bal}]),
                    )
                    assert r.status_code == 200

                # Burst of 30 out-of-order requests in S-ISO-A + 5 in S-ISO-B concurrently
                seqs_a = list(range(2, 32))
                # Reverse order to stress OOO buffering
                coros = [
                    client.post("/decide", json=transfer("S-ISO-A", seq, mins=seq, amount=1000))
                    for seq in reversed(seqs_a)
                ] + [
                    client.post("/decide", json=transfer("S-ISO-B", seq, mins=seq, amount=2000))
                    for seq in reversed(range(2, 7))
                ]
                resps = await asyncio.gather(*coros)
                resps_a = list(reversed(resps[:30]))
                resps_b = list(reversed(resps[30:]))

                # S-ISO-A: 30 transfers of 1000 from 100000 -> final balance 70000
                for idx, resp in enumerate(resps_a, start=1):
                    assert resp.status_code == 200
                    assert resp.json()["balance_after"] == 100000 - idx * 1000

                # S-ISO-B: 5 transfers of 2000 from 5000 -> 2 APPROVE, 3 DECLINE (isolated from S-ISO-A!)
                assert [r.json()["decision"] for r in resps_b] == ["APPROVE", "APPROVE", "DECLINE", "DECLINE", "DECLINE"]
                assert [r.json()["balance_after"] for r in resps_b] == [3000, 1000, 1000, 1000, 1000]

        asyncio.run(run())

    def test_out_of_order_rules_update_and_duplicate_after_rule_change(self):
        async def run():
            compiler = MapCompiler({
                "R-1": CompiledRuleset(Outcome("APPROVE", "NONE"), ()),
                "R-2": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (Rule("R-DEC", 10, True, Compare("event.amount", "gte", 100), Outcome("DECLINE", "MULE_ACTIVITY"), True),),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start("S-RU", [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}], version="R-1"),
                )
                # Send seq 4 (TRANSFER after RULES_UPDATE), seq 2 (TRANSFER before RULES_UPDATE), seq 3 (RULES_UPDATE) OOO!
                ev2 = transfer("S-RU", 2, mins=1, amount=1000)
                ev3 = {
                    "session_id": "S-RU", "seq": 3, "ts": ts_str(2), "received_at": ts_str(2),
                    "type": "RULES_UPDATE",
                    "rules": {
                        "version": "R-2",
                        "default": {"decision": "APPROVE", "reason": "NONE"},
                        "rules": [{"id": "R-DEC", "priority": 10, "enabled": True, "text": "dec"}],
                    },
                }
                ev4 = transfer("S-RU", 4, mins=3, amount=1000)

                r4_task = asyncio.create_task(client.post("/decide", json=ev4))
                r3_task = asyncio.create_task(client.post("/decide", json=ev3))
                await asyncio.sleep(0.02)
                r2_task = asyncio.create_task(client.post("/decide", json=ev2))
                r2, r3, r4 = await asyncio.gather(r2_task, r3_task, r4_task)

                assert r2.json()["decision"] == "APPROVE"  # evaluated under R-1
                assert r3.json()["decision"] == "ACK"
                assert r4.json()["decision"] == "DECLINE"  # evaluated under R-2

                # Duplicate of seq 2 AFTER rule change MUST replay APPROVE!
                r2_dup = await client.post("/decide", json=ev2)
                assert r2_dup.status_code == 200
                assert r2_dup.json() == r2.json()

                # Conflicting payload for seq 2 -> 409 PAYLOAD_MISMATCH
                ev2_bad = dict(ev2, amount=2000)
                r2_bad = await client.post("/decide", json=ev2_bad)
                assert r2_bad.status_code == 409 and r2_bad.json() == {"error": "PAYLOAD_MISMATCH"}

        asyncio.run(run())

    def test_concurrent_duplicate_deliveries_and_conflicting_in_flight_duplicate(self):
        async def run():
            app = create_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start("S-DUP", [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}], gap_timeout_ms=200),
                )
                ev3 = transfer("S-DUP", 3, mins=2, amount=1000)
                ev3_conflict = transfer("S-DUP", 3, mins=2, amount=9999)
                # Send two identical seq 3 while waiting on seq 2 + one conflicting seq 3
                t1 = asyncio.create_task(client.post("/decide", json=ev3))
                await asyncio.sleep(0.01)
                t2 = asyncio.create_task(client.post("/decide", json=ev3))
                t_conflict = asyncio.create_task(client.post("/decide", json=ev3_conflict))
                await asyncio.sleep(0.01)
                t_seq2 = asyncio.create_task(client.post("/decide", json=transfer("S-DUP", 2, mins=1, amount=500)))
                r1, r2, rc, r_seq2 = await asyncio.gather(t1, t2, t_conflict, t_seq2)

                assert r_seq2.status_code == 200 and r_seq2.json()["balance_after"] == 9500
                assert r1.status_code == 200 and r2.status_code == 200
                assert r1.json() == r2.json()
                assert r1.json()["balance_after"] == 8500  # debited ONLY once
                assert rc.status_code == 409 and rc.json() == {"error": "PAYLOAD_MISMATCH"}

        asyncio.run(run())

    def test_gap_expiry_late_arrival_invalid_then_corrected_and_compilation_failure(self):
        async def run():
            compiler = MapCompiler({
                "R-OK": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (Rule("R-1", 10, True, Compare("event.amount", "gte", 5000), Outcome("HOLD", "MULE_ACTIVITY"), True),),
                ),
                "R-BAD": CompilationError("bad english"),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start(
                        "S-GAP", [{"account_id": "A-1", "customer_id": "C-1", "balance": 20000}],
                        rules=[{"id": "R-1", "priority": 10, "enabled": True, "text": "hold"}],
                        version="R-OK", gap_timeout_ms=80,
                    ),
                )
                # Invalid seq 2 (non-positive amount) -> 400 INVALID_FIELD, does NOT take turn!
                bad2 = transfer("S-GAP", 2, mins=1, amount=0)
                r_bad = await client.post("/decide", json=bad2)
                assert r_bad.status_code == 400 and r_bad.json() == {"error": "INVALID_FIELD"}

                # Corrected seq 2 -> succeeds!
                good2 = transfer("S-GAP", 2, mins=1, amount=1000)
                r_good = await client.post("/decide", json=good2)
                assert r_good.status_code == 200 and r_good.json()["balance_after"] == 19000

                # Drop seq 3; send seq 4 -> waits ~80ms gap expiry then processes!
                r4 = await client.post("/decide", json=transfer("S-GAP", 4, mins=3, amount=1000))
                assert r4.status_code == 200 and r4.json()["balance_after"] == 18000

                # Late arrival of dropped seq 3 -> 409 STALE_SEQ!
                r3_late = await client.post("/decide", json=transfer("S-GAP", 3, mins=2, amount=1000))
                assert r3_late.status_code == 409 and r3_late.json() == {"error": "STALE_SEQ"}

                # seq 5: RULES_UPDATE failing compilation -> 422 COMPILATION_FAILED, takes turn, previous ruleset stays!
                bad_ru = {
                    "session_id": "S-GAP", "seq": 5, "ts": ts_str(4), "received_at": ts_str(4),
                    "type": "RULES_UPDATE",
                    "rules": {
                        "version": "R-BAD",
                        "default": {"decision": "APPROVE", "reason": "NONE"},
                        "rules": [{"id": "R-X", "priority": 10, "enabled": True, "text": "broken"}],
                    },
                }
                r5 = await client.post("/decide", json=bad_ru)
                assert r5.status_code == 422 and r5.json() == {"error": "COMPILATION_FAILED"}

                # Duplicate of failed RULES_UPDATE replays 422!
                r5_dup = await client.post("/decide", json=bad_ru)
                assert r5_dup.status_code == 422 and r5_dup.json() == {"error": "COMPILATION_FAILED"}

                # seq 6: subsequent event still uses R-OK (amount 6000 -> HOLD)
                r6 = await client.post("/decide", json=transfer("S-GAP", 6, mins=5, amount=6000))
                assert r6.status_code == 200 and r6.json()["decision"] == "HOLD"

        asyncio.run(run())


# =============================================================================
# 3. FACTS AND FEATURES AUDIT
# =============================================================================


class TestFactsAndFeaturesAudit:
    def test_window_boundaries_declined_in_history_new_rules_and_latest_missing_memo(self):
        async def run():
            compiler = MapCompiler({
                "R-1": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (Rule("R-DEC", 10, True, Compare("event.amount", "eq", 777), Outcome("DECLINE", "MULE_ACTIVITY"), True),),
                ),
                "R-2": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (
                        Rule(
                            "R-FEAT", 10, True,
                            All((
                                Compare("f.out_count_10m", "gte", 0),
                                Compare("f.out_sum_30m", "gte", 0),
                                Compare("f.out_sum_30m_inc", "gte", 0),
                                Compare("f.last_memo", "is_missing", None),
                                Compare("f.card_30m", "gte", 0),
                                Compare("f.tr_max_60m", "gte", 0),
                            )),
                            Outcome("HOLD", "MULE_ACTIVITY"),
                            True,
                        ),
                    ),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start(
                        "F-1", [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                        rules=[{"id": "R-DEC", "priority": 10, "enabled": True, "text": "dec"}],
                        version="R-1",
                    ),
                )
                # seq 2 at t=0:00 (0m00s) — declined transfer of 777 with memo "older"
                r2 = await client.post("/decide", json=transfer("F-1", 2, mins=0, secs=10, amount=777, memo="older"))
                assert r2.json()["decision"] == "DECLINE"

                # seq 3 at t=0:11 (0m11s) — approved transfer of 1000 with NO memo (absent)
                r3 = await client.post("/decide", json=transfer("F-1", 3, mins=0, secs=11, amount=1000, include_memo=False))
                assert r3.json()["decision"] == "APPROVE"

                # seq 4: RULES_UPDATE introducing R-2 (reads features over events before update!)
                await client.post("/decide", json={
                    "session_id": "F-1", "seq": 4, "ts": ts_str(5), "received_at": ts_str(5),
                    "type": "RULES_UPDATE",
                    "rules": {
                        "version": "R-2",
                        "default": {"decision": "APPROVE", "reason": "NONE"},
                        "rules": [{"id": "R-FEAT", "priority": 10, "enabled": True, "text": "feat"}],
                    },
                })

                # seq 5 at t=10m10s — EXACTLY 10m00s after seq 2 (cutoff inclusive!) and 9m59s after seq 3
                r5 = await client.post("/decide", json=transfer("F-1", 5, mins=10, secs=10, amount=2000, memo="now"))
                f5 = r5.json()["facts"]
                # Declined seq 2 IS counted + seq 3 IS counted -> out_count_10m == 2!
                assert f5["f.out_count_10m"] == 2
                # out_sum_30m excludes current (777 + 1000 = 1777), out_sum_30m_inc includes current (3777)
                assert f5["f.out_sum_30m"] == 1777
                assert f5["f.out_sum_30m_inc"] == 3777
                # Latest earlier transfer (seq 3) had missing memo -> f.last_memo MUST be None (NOT "older"!)
                assert f5["f.last_memo"] is None
                # Missing group key: TRANSFER has no card_id -> f.card_30m MUST be None (NOT 0!)
                assert f5["f.card_30m"] is None
                assert f5["f.tr_max_60m"] == 1000

                # seq 6 at t=10m11s — 10m01s after seq 2 (1 second OUTSIDE cutoff!)
                # seq 3 (0m11s) is EXACTLY 10m00s before seq 6 (still inside), seq 5 (10m10s) is 1s before (inside)
                r6 = await client.post("/decide", json=transfer("F-1", 6, mins=10, secs=11, amount=500, memo="next"))
                f6 = r6.json()["facts"]
                assert f6["f.out_count_10m"] == 2  # seq 3 and seq 5 (seq 2 dropped off by 1 second!)
                assert f6["f.last_memo"] == "now"

        asyncio.run(run())

    def test_missing_value_vs_numeric_zero_and_mfs_cashout_device_id_behavior(self):
        async def run():
            compiler = MapCompiler({
                "R-ZERO": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (
                        Rule(
                            "R-Z", 10, True,
                            All((
                                Compare("f.bills_20m", "eq", 0),
                                Compare("f.tr_max_60m", "is_missing", None),
                                Compare("f.dev_big_60m", "gte", 0),
                            )),
                            Outcome("HOLD", "MULE_ACTIVITY"),
                            True,
                        ),
                    ),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                await client.post(
                    "/decide",
                    json=session_start(
                        "F-2", [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                        rules=[{"id": "R-Z", "priority": 10, "enabled": True, "text": "z"}],
                        version="R-ZERO",
                    ),
                )
                # seq 2: MFS_CASHOUT with NO device_id (official schema)
                r2 = await client.post("/decide", json={
                    "session_id": "F-2", "seq": 2, "ts": ts_str(1), "received_at": ts_str(1),
                    "type": "MFS_CASHOUT", "customer": customer("C-1"),
                    "account_id": "A-1", "amount": 15000, "agent_id": "AG-1", "geo": "Dhaka",
                })
                f2 = r2.json()["facts"]
                assert f2["f.bills_20m"] == 0        # count with present account_id -> numeric 0
                assert f2["f.tr_max_60m"] is None    # max with no earlier transfers -> None (missing)
                assert f2["f.dev_big_60m"] is None   # MFS_CASHOUT has no device_id -> None (missing)
                assert r2.json()["decision"] == "APPROVE"  # f.dev_big_60m >= 0 is False when missing

                # seq 3: TRANSFER on D-1: earlier MFS_CASHOUT had no device_id -> f.dev_big_60m == 0 (not 1)
                r3 = await client.post("/decide", json=transfer("F-2", 3, mins=2, amount=15000, device_id="D-1"))
                f3 = r3.json()["facts"]
                assert f3["f.dev_big_60m"] == 0
                assert f3["f.bills_20m"] == 0
                assert f3["f.tr_max_60m"] is None
                assert r3.json()["decision"] == "HOLD"

        asyncio.run(run())

    def test_failed_session_start_compilation_and_midnight_rollover_and_operator_semantics(self):
        async def run():
            compiler = MapCompiler({
                "R-START-BAD": CompilationError("cannot compile"),
                "R-OPS": CompiledRuleset(
                    Outcome("APPROVE", "NONE"),
                    (
                        # Rule 1: missing memo with neq MUST be False (does NOT match)
                        Rule("R-NEQ-MISS", 10, True, Compare("event.memo", "neq", "x"), Outcome("DECLINE", "MULE_ACTIVITY"), False),
                        # Rule 2: missing memo with not_in MUST be False (does NOT match)
                        Rule("R-NOTIN-MISS", 20, True, Compare("event.memo", "not_in", ["x"]), Outcome("DECLINE", "MULE_ACTIVITY"), False),
                        # Rule 3: Not(eq) on missing memo MUST be True (matches!)
                        Rule("R-NOT-EQ-MISS", 30, True, Not(Compare("event.memo", "eq", "x")), Outcome("HOLD", "SOCIAL_ENGINEERING_SCAM"), False),
                        # Rule 4: bool true != int 1 (counterparty.is_new == 1 MUST be False!)
                        Rule("R-BOOL-INT", 40, True, Compare("counterparty.is_new", "eq", 1), Outcome("DECLINE", "ACCOUNT_TAKEOVER"), False),
                        # Rule 5: mixed-type in list ["100", True] vs int 100 MUST be False; [100, True] vs int 100 MUST be True
                        Rule("R-MIXED-FALSE", 50, True, Compare("event.amount", "in", ["100", True]), Outcome("DECLINE", "CARD_TESTING"), False),
                        # Rule 6: empty not_in on present fact MUST be True
                        Rule("R-EMPTY-NOTIN", 60, True, Compare("event.rail", "not_in", []), Outcome("HOLD", "MULE_ACTIVITY"), False),
                        # Rule 7: Unicode NFC vs NFD in contains_any vs eq
                        Rule("R-NFC", 70, True, Compare("event.counterparty.name", "contains_any", ["caf\u00e9"]), Outcome("HOLD", "CARD_TESTING"), False),
                        # Rule 8: first_seen_days across midnight
                        Rule("R-DAYS", 80, True, Compare("counterparty.first_seen_days", "gte", 0), Outcome("HOLD", "DORMANT_REACTIVATION"), False),
                    ),
                ),
            })
            app = create_app(compiler)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                # 1. Failed SESSION_START -> 422, takes seq 1, session exists with accounts + default and 0 rules
                bad_start = session_start(
                    "S-422", [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}],
                    rules=[{"id": "R-X", "priority": 10, "enabled": True, "text": "bad"}],
                    version="R-START-BAD",
                    default={"decision": "HOLD", "reason": "MULE_ACTIVITY"},
                )
                r1 = await client.post("/decide", json=bad_start)
                assert r1.status_code == 422 and r1.json() == {"error": "COMPILATION_FAILED"}
                # Duplicate of failed SESSION_START replays 422
                r1_dup = await client.post("/decide", json=bad_start)
                assert r1_dup.status_code == 422 and r1_dup.json() == {"error": "COMPILATION_FAILED"}
                # seq 2 runs against ruleset default (HOLD / MULE_ACTIVITY) with zero active rules
                r2 = await client.post("/decide", json=transfer("S-422", 2, mins=1, amount=1000))
                assert r2.status_code == 200
                assert r2.json()["decision"] == "HOLD"
                assert r2.json()["reason_codes"] == ["MULE_ACTIVITY"]
                assert r2.json()["matched_rules"] == []
                assert r2.json()["balance_after"] == 9000

                # 2. Operator/type strictness + midnight rollover session
                await client.post(
                    "/decide",
                    json=session_start(
                        "S-OPS", [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}],
                        rules=[
                            {"id": "R-NEQ-MISS", "priority": 10, "enabled": True, "text": "a"},
                            {"id": "R-NOTIN-MISS", "priority": 20, "enabled": True, "text": "b"},
                            {"id": "R-NOT-EQ-MISS", "priority": 30, "enabled": True, "text": "c"},
                            {"id": "R-BOOL-INT", "priority": 40, "enabled": True, "text": "d"},
                            {"id": "R-MIXED-FALSE", "priority": 50, "enabled": True, "text": "e"},
                            {"id": "R-EMPTY-NOTIN", "priority": 60, "enabled": True, "text": "f"},
                            {"id": "R-NFC", "priority": 70, "enabled": True, "text": "g"},
                            {"id": "R-DAYS", "priority": 80, "enabled": True, "text": "h"},
                        ],
                        version="R-OPS",
                    ),
                )
                # Send at 2026-12-11T00:05:00+06:00 (mins=95 after 22:30), first_seen="2026-12-10" -> 1 calendar day!
                ev = transfer("S-OPS", 2, mins=95, amount=100, first_seen="2026-12-10", include_memo=False)
                ev["counterparty"]["name"] = "CAFE\u0301 Shop"  # NFD uppercase!
                ro = await client.post("/decide", json=ev)
                body = ro.json()
                assert body["matched_rules"] == ["R-NOT-EQ-MISS", "R-EMPTY-NOTIN", "R-NFC", "R-DAYS"]
                assert body["facts"]["counterparty.first_seen_days"] == 1
                assert body["facts"]["counterparty.is_new"] is False

        asyncio.run(run())
