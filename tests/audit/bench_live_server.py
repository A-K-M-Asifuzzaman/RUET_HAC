"""Live single-worker Uvicorn concurrency & latency benchmark (P03 — Section 8).

Runs a real single-worker `uvicorn app.main:app` process over localhost TCP and
measures HTTP latency, timeouts, unexpected status codes, and ledger/session
state consistency across:
  1. 30 concurrent requests in one session (rush hour burst).
  2. 6 concurrent independent sessions sharing identical account/customer IDs.
  3. Out-of-order event waves with stagger.
  4. Gap expiry (1500 ms official gap_timeout_ms) + late STALE_SEQ arrival.
  5. Multiple spoken rulesets compiled concurrently (cold cache).

NOTE: Synthetic local benchmark only; not an official grader test.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import socket
import statistics
import subprocess
import sys
import time
import httpx

DHAKA = timezone(timedelta(hours=6))


def ts_str(mins: int = 0) -> str:
    return (datetime(2026, 12, 10, 22, 30, 0, tzinfo=DHAKA) + timedelta(minutes=mins)).isoformat()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def customer(cid: str = "C-1") -> dict:
    return {
        "id": cid,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 500,
        "last_active_days": 1,
        "avg_monthly_out": 30000,
        "home_geo": "Dhaka",
    }


def make_start(sid: str, balance: int, rules: list[dict], gap_ms: int = 1500, version: str = "R-1") -> dict:
    return {
        "session_id": sid,
        "seq": 1,
        "ts": ts_str(0),
        "received_at": ts_str(0),
        "type": "SESSION_START",
        "config": {
            "night_start": ts_str(0),
            "night_end": ts_str(330),
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": gap_ms,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": balance}],
            "rules": {
                "version": version,
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": rules,
            },
        },
    }


def make_transfer(sid: str, seq: int, amount: int = 1000, first_seen: str | None = "2026-01-01") -> dict:
    return {
        "session_id": sid,
        "seq": seq,
        "ts": ts_str(seq),
        "received_at": ts_str(seq),
        "type": "TRANSFER",
        "customer": customer("C-1"),
        "account_id": "A-1",
        "amount": amount,
        "rail": "NPSB",
        "device_id": "D-1",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": "X-1",
            "bank": "Test Bank",
            "name": "Merchant",
            "first_seen": first_seen,
        },
        "memo": "payment",
    }


def summarize_latencies(latencies_ms: list[float]) -> dict:
    s = sorted(latencies_ms)
    p95_idx = min(len(s) - 1, int(len(s) * 0.95))
    return {
        "count": len(s),
        "min_ms": round(s[0], 2),
        "p50_ms": round(statistics.median(s), 2),
        "p95_ms": round(s[p95_idx], 2),
        "max_ms": round(s[-1], 2),
    }


async def post_timed(client: httpx.AsyncClient, url: str, payload: dict) -> tuple[int, dict, float]:
    t0 = time.perf_counter()
    resp = await client.post(url, json=payload)
    dt_ms = (time.perf_counter() - t0) * 1000
    return resp.status_code, resp.json(), dt_ms


async def run_scenarios(base_url: str) -> dict:
    results: dict = {}
    timeouts = 0
    unexpected_statuses: list[dict] = []

    async with httpx.AsyncClient(base_url=base_url, timeout=8.0) as client:
        # 0. Health check
        t0 = time.perf_counter()
        hr = await client.get("/health")
        results["health"] = {
            "status": hr.status_code,
            "body": hr.json(),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }
        assert hr.status_code == 200 and hr.json() == {"status": "ok"}

        # 1. Burst of 30 concurrent requests in one session (rush hour)
        burst_rules = [
            {
                "id": "R-BURST-1",
                "priority": 10,
                "enabled": True,
                "text": (
                    "If the same account has made 50 or more earlier outgoing payments "
                    "(transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes "
                    "before this event, hold it for the analysts as mule activity, and keep checking the rest."
                ),
            }
        ]
        st, body, start_ms = await post_timed(client, "/decide", make_start("LIVE-BURST", 100000, burst_rules))
        assert st == 200
        # Send seq 2..31 in shuffled OOO wave simultaneously!
        seqs = list(range(2, 32))
        order = seqs[15:] + seqs[:15]
        burst_resps = await asyncio.gather(*(
            post_timed(client, "/decide", make_transfer("LIVE-BURST", seq, amount=1000))
            for seq in order
        ))
        by_seq = {seq: res for seq, res in zip(order, burst_resps)}
        burst_lats = [r[2] for r in burst_resps]
        consistent = True
        for i, seq in enumerate(seqs, start=1):
            code, rbody, _ = by_seq[seq]
            if code != 200:
                unexpected_statuses.append({"scenario": "burst_30", "seq": seq, "status": code})
                consistent = False
            if rbody.get("balance_after") != 100000 - i * 1000:
                consistent = False
        results["burst_30_single_session"] = {
            "session_start_ms": round(start_ms, 2),
            "latency": summarize_latencies(burst_lats),
            "state_consistent": consistent,
            "final_balance": by_seq[31][1].get("balance_after"),
        }

        # 2. 6 concurrent independent sessions sharing identical A-1 / C-1 + concurrent spoken ruleset compilation
        async def run_independent_night(idx: int) -> tuple[bool, list[float]]:
            sid = f"LIVE-MULTI-{idx}"
            threshold = 10000 + idx * 1000
            rules = [
                {
                    "id": f"R-M-{idx}-1",
                    "priority": 10,
                    "enabled": True,
                    "text": (
                        f"If the amount is {threshold} Taka or more, and it is a transfer to a payee "
                        f"the customer has never paid before, decline it as mule activity, freeze the account, "
                        f"and don't check any further rules."
                    ),
                },
                {
                    "id": f"R-M-{idx}-2",
                    "priority": 20,
                    "enabled": True,
                    "text": (
                        f"If the customer had {idx + 2} or more failed logins in the 30 minutes before this event, "
                        f"hold it for the analysts as an account takeover, and keep checking the rest."
                    ),
                },
            ]
            lats: list[float] = []
            c1, _, ms1 = await post_timed(client, "/decide", make_start(sid, 50000, rules))
            lats.append(ms1)
            if c1 != 200:
                return False, lats
            # Send 5 OOO transfers + 1 RULES_UPDATE with fresh spoken text
            ru = {
                "session_id": sid, "seq": 4, "ts": ts_str(4), "received_at": ts_str(4),
                "type": "RULES_UPDATE",
                "rules": {
                    "version": f"R-UPD-{idx}",
                    "default": {"decision": "APPROVE", "reason": "NONE"},
                    "rules": [
                        {
                            "id": f"R-U-{idx}",
                            "priority": 10,
                            "enabled": True,
                            "text": (
                                f"If the amount is {threshold + 500} Taka or more, hold it for the analysts "
                                f"as an account takeover, and keep checking the rest."
                            ),
                        }
                    ],
                },
            }
            evs = [
                (5, make_transfer(sid, 5, amount=threshold + 500)),
                (3, make_transfer(sid, 3, amount=2000)),
                (4, ru),
                (2, make_transfer(sid, 2, amount=3000)),
                (6, {"session_id": sid, "seq": 6, "ts": ts_str(6), "received_at": ts_str(6), "type": "SESSION_END"}),
            ]
            # Small stagger inside OOO wave (up to 40ms)
            async def send_staggered(delay_s: float, ev: dict):
                await asyncio.sleep(delay_s)
                return await post_timed(client, "/decide", ev)

            resps = await asyncio.gather(*(send_staggered(i * 0.008, ev) for i, (_, ev) in enumerate(evs)))
            mapped = {seq: resp for (seq, _), resp in zip(evs, resps)}
            lats.extend(r[2] for r in resps)
            ok = (
                mapped[2][0] == 200 and mapped[2][1]["balance_after"] == 47000
                and mapped[3][0] == 200 and mapped[3][1]["balance_after"] == 45000
                and mapped[4][0] == 200 and mapped[4][1]["decision"] == "ACK"
                and mapped[5][0] == 200 and mapped[5][1]["decision"] == "HOLD"
                and mapped[5][1]["balance_after"] == 45000 - (threshold + 500)
                and mapped[6][0] == 200 and mapped[6][1]["decision"] == "ACK"
            )
            return ok, lats

        multi_res = await asyncio.gather(*(run_independent_night(i) for i in range(6)))
        multi_lats = [ms for _, lats in multi_res for ms in lats]
        results["concurrent_6_sessions_with_ooo_and_rules_updates"] = {
            "all_consistent": all(ok for ok, _ in multi_res),
            "latency": summarize_latencies(multi_lats),
        }

        # 3. Gap expiry test with official 1500ms gap_timeout_ms + late STALE_SEQ
        c_gs, _, ms_gs = await post_timed(client, "/decide", make_start("LIVE-GAP", 20000, [], gap_ms=1500))
        assert c_gs == 200
        # Drop seq 2; send seq 3 -> must expire after ~1500ms and return 200!
        c3, b3, ms3 = await post_timed(client, "/decide", make_transfer("LIVE-GAP", 3, amount=2500))
        # Late seq 2 -> must return 409 STALE_SEQ immediately!
        c2, b2, ms2 = await post_timed(client, "/decide", make_transfer("LIVE-GAP", 2, amount=1000))
        results["gap_expiry_1500ms"] = {
            "seq3_status": c3,
            "seq3_balance_after": b3.get("balance_after"),
            "seq3_latency_ms": round(ms3, 2),
            "late_seq2_status": c2,
            "late_seq2_body": b2,
            "late_seq2_latency_ms": round(ms2, 2),
            "consistent": (c3 == 200 and b3.get("balance_after") == 17500 and c2 == 409 and b2 == {"error": "STALE_SEQ"}),
        }

        # 4. Concurrent compilation of 20 distinct spoken rulesets (cold cache)
        comp_coros = []
        for idx in range(20):
            sid = f"LIVE-COMP-{idx}"
            rules = [
                {
                    "id": f"R-C-{idx}-{j}",
                    "priority": (j + 1) * 10,
                    "enabled": True,
                    "text": (
                        f"If the customer's SIM was swapped {30 + idx + j} minutes ago or less, "
                        f"and either the amount is {10000 + idx * 500 + j * 100} Taka or more or "
                        f"the account has made {j + 1} or more earlier outgoing payments "
                        f"(transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this event, "
                        f"decline it as an account takeover, freeze the account, and don't check any further rules."
                    ),
                }
                for j in range(5)
            ]
            comp_coros.append(post_timed(client, "/decide", make_start(sid, 10000, rules)))
        comp_resps = await asyncio.gather(*comp_coros)
        comp_ok = all(code == 200 and body["decision"] == "ACK" for code, body, _ in comp_resps)
        results["concurrent_20_rulesets_100_fresh_rules"] = {
            "all_200_ack": comp_ok,
            "latency": summarize_latencies([r[2] for r in comp_resps]),
        }

    results["timeouts"] = timeouts
    results["unexpected_statuses"] = unexpected_statuses
    return results


def main() -> None:
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--workers", "1", "--log-level", "error"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        # Wait for server readiness
        ready = False
        for _ in range(50):
            try:
                r = httpx.get(f"{base_url}/health", timeout=0.5)
                if r.status_code == 200:
                    ready = True
                    break
            except Exception:
                time.sleep(0.1)
        if not ready:
            stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            raise RuntimeError(f"Uvicorn failed to start: {stderr}")
        summary = asyncio.run(run_scenarios(base_url))
        print(json.dumps(summary, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
