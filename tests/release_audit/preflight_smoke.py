"""Clean-process deployment preflight smoke test (P05 — Section 7).

Launches the exact production command:
  python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
using a clean PORT environment variable, then verifies GET /health and
POST /decide activating the real production RuleCompiler.
"""

from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import sys
import time
import httpx


def pick_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]


def main() -> None:
    port = pick_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    cmd = f'{shlex.quote(sys.executable)} -m uvicorn app.main:app --host 0.0.0.0 --port "${{PORT:-8000}}" --workers 1 --log-level error'
    t_boot = time.perf_counter()
    proc = subprocess.Popen(["/bin/sh", "-c", cmd], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    base_url = f"http://127.0.0.1:{port}"
    try:
        ready_ms = None
        for _ in range(80):
            try:
                r = httpx.get(f"{base_url}/health", timeout=0.5)
                if r.status_code == 200 and r.json() == {"status": "ok"}:
                    ready_ms = round((time.perf_counter() - t_boot) * 1000, 2)
                    health_body = r.json()
                    health_status = r.status_code
                    break
            except Exception:
                time.sleep(0.05)
        if ready_ms is None:
            err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            raise RuntimeError(f"Server failed to become ready: {err}")

        # Exercise real RuleCompiler via POST /decide
        start_ev = {
            "session_id": "PREFLIGHT-1",
            "seq": 1,
            "ts": "2026-12-10T22:30:00+06:00",
            "received_at": "2026-12-10T22:30:00+06:00",
            "type": "SESSION_START",
            "config": {
                "night_start": "2026-12-10T22:30:00+06:00",
                "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5,
                "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                "rules": {
                    "version": "PF-1",
                    "default": {"decision": "APPROVE", "reason": "NONE"},
                    "rules": [
                        {
                            "id": "R-PF",
                            "priority": 10,
                            "enabled": True,
                            "text": (
                                "If the amount is 25000 Taka or more and the event was not made from the "
                                "customer's home city, decline it as an account takeover, freeze the account, "
                                "and don't check any further rules."
                            ),
                        }
                    ],
                },
            },
        }
        t0 = time.perf_counter()
        r1 = httpx.post(f"{base_url}/decide", json=start_ev, timeout=8.0)
        start_ms = round((time.perf_counter() - t0) * 1000, 2)
        assert r1.status_code == 200 and r1.json()["decision"] == "ACK"

        tx_ev = {
            "session_id": "PREFLIGHT-1",
            "seq": 2,
            "ts": "2026-12-10T22:31:00+06:00",
            "received_at": "2026-12-10T22:31:00+06:00",
            "type": "TRANSFER",
            "customer": {
                "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
                "account_age_days": 300, "last_active_days": 1,
                "avg_monthly_out": 20000, "home_geo": "Rajshahi",
            },
            "account_id": "A-1",
            "amount": 30000,
            "rail": "NPSB",
            "device_id": "D-1",
            "geo": "Dhaka",
            "counterparty": {
                "account_id": "X-1", "bank": "Test Bank", "name": "Payee", "first_seen": None,
            },
            "memo": "smoke test",
        }
        t1 = time.perf_counter()
        r2 = httpx.post(f"{base_url}/decide", json=tx_ev, timeout=8.0)
        tx_ms = round((time.perf_counter() - t1) * 1000, 2)
        b2 = r2.json()
        assert r2.status_code == 200
        assert b2["decision"] == "DECLINE"
        assert b2["reason_codes"] == ["ACCOUNT_TAKEOVER"]
        assert b2["matched_rules"] == ["R-PF"]
        assert b2["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
        assert b2["balance_after"] == 50000
        assert b2["facts"] == {"txn.geo_is_home": False}

        print(json.dumps({
            "port": port,
            "bind_host": "0.0.0.0",
            "workers": 1,
            "startup_ready_ms": ready_ms,
            "health_status": health_status,
            "health_body": health_body,
            "session_start_status": r1.status_code,
            "session_start_ms": start_ms,
            "transfer_status": r2.status_code,
            "transfer_ms": tx_ms,
            "transfer_decision": b2["decision"],
            "transfer_matched_rules": b2["matched_rules"],
            "transfer_actions": b2["actions"],
            "transfer_facts": b2["facts"],
        }, indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
