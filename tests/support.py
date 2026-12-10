from datetime import datetime, timedelta
from unittest import IsolatedAsyncioTestCase

from httpx import ASGITransport, AsyncClient

from app.compiler import CompilationError, supplied_default
from app.main import create_app
from app.models import CompiledRuleset, Rule

MIDNIGHT = datetime.fromisoformat("2026-12-11T00:00:00+06:00")
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def timestamp(seconds: int) -> str:
    return (MIDNIGHT + timedelta(seconds=seconds)).isoformat()


def request(seq, kind, session="night", seconds=None, **fields):
    when = timestamp(seq if seconds is None else seconds)
    return {"session_id": session, "seq": seq, "type": kind, "ts": when, "received_at": when, **fields}


def profile(customer_id="customer-a", **fields):
    return {
        "id": customer_id, "segment": "GENERAL", "age_band": "26-35",
        "account_age_days": 5, "last_active_days": 2, "avg_monthly_out": 30,
        "home_geo": "Dhaka", **fields,
    }


def transfer(seq, session="night", **fields):
    payload = {
        "customer": profile(), "account_id": "account-a", "amount": 10,
        "rail": "INTERNAL", "device_id": "device-a", "geo": "Dhaka",
        "counterparty": {"account_id": "account-b", "bank": "bank", "name": "payee", "first_seen": None},
    }
    return request(seq, "TRANSFER", session, **(payload | fields))


def spoken(rules=(), decision="APPROVE", reason="NONE", version="edition"):
    return {
        "version": version, "default": {"decision": decision, "reason": reason},
        "rules": [
            {"id": rule.id, "enabled": rule.enabled, "priority": rule.priority, "text": f"Fixture {rule.id}"}
            for rule in rules
        ],
    }


def start(session="night", rules=None, balance=100, capacity=2, gap=70):
    return request(1, "SESSION_START", session, config={
        "night_start": timestamp(-60), "night_end": timestamp(86400),
        "hold_capacity_per_hour": capacity, "gap_timeout_ms": gap,
        "accounts": [
            {"account_id": "account-a", "customer_id": "customer-a", "balance": balance},
            {"account_id": "account-b", "customer_id": "customer-b", "balance": 0},
        ],
        "rules": spoken() if rules is None else rules,
    })


class FixtureCompiler:
    def __init__(self, *rules: Rule):
        self.rules = {f"Fixture {rule.id}": rule for rule in rules}

    async def compile(self, ruleset):
        try:
            rules = tuple(self.rules[rule["text"]] for rule in ruleset["rules"])
        except KeyError as exc:
            raise CompilationError("Unconfigured test rule") from exc
        return CompiledRuleset(supplied_default(ruleset), rules)


class ApiCase(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = await self.client_for(FixtureCompiler())

    async def client_for(self, compiler):
        app = create_app(compiler)
        await self.enterAsyncContext(app.router.lifespan_context(app))
        return await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://night-watch.test", timeout=2)
        )

    async def decide(self, event, *, client=None):
        reply = await (client or self.client).post("/decide", json=event)
        return reply.status_code, reply.json()

    async def body(self, event, *, client=None):
        status, body = await self.decide(event, client=client)
        self.assertEqual(status, 200, body)
        return body
