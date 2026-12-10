"""HTTP behaviour with the production spoken-rule compiler (no fixtures)."""

import asyncio

from .support import ACK, ApiCase, request, start, transfer

FAILED = {"error": "COMPILATION_FAILED"}


def ruleset(*texts, decision="APPROVE", reason="NONE", enabled=True):
    return {
        "version": "v", "default": {"decision": decision, "reason": reason},
        "rules": [{"id": f"R-{i}", "priority": i, "enabled": enabled, "text": t} for i, t in enumerate(texts, 1)],
    }


HOLD_BIG = "If the amount is 50 or more, hold it for the analysts as mule activity, and keep checking the rest."


class ProductionCompiler(ApiCase):
    async def asyncSetUp(self):
        from app.main import create_app
        from httpx import ASGITransport, AsyncClient

        app = create_app()  # production default, exactly what uvicorn serves
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://night-watch.test", timeout=5)
        )

    async def test_start_and_rule_match(self):
        self.assertEqual(await self.body(start(rules=ruleset(HOLD_BIG))), ACK)
        body = await self.body(transfer(2, amount=60))
        self.assertEqual((body["decision"], body["reason_codes"], body["matched_rules"]),
                         ("HOLD", ["MULE_ACTIVITY"], ["R-1"]))

    async def test_failed_start_uses_default_and_replays_422(self):
        bad = start(rules=ruleset("this sentence has no outcome at all", decision="HOLD"))
        self.assertEqual(await self.decide(bad), (422, FAILED))
        self.assertEqual(await self.decide(bad), (422, FAILED))
        body = await self.body(transfer(2, amount=10))
        self.assertEqual((body["decision"], body["matched_rules"]), ("HOLD", []))

    async def test_failed_update_keeps_previous_rules(self):
        await self.body(start(rules=ruleset(HOLD_BIG), balance=1000))
        update = request(2, "RULES_UPDATE", rules=ruleset("gibberish"))
        self.assertEqual(await self.decide(update), (422, FAILED))
        body = await self.body(transfer(3, amount=60))
        self.assertEqual(body["matched_rules"], ["R-1"])
        good = request(4, "RULES_UPDATE", rules=ruleset(
            "Decline it as card testing when the amount is 50 or more. Don't check any further rules."))
        self.assertEqual(await self.body(good), ACK)
        body = await self.body(transfer(5, amount=60))
        self.assertEqual((body["decision"], body["reason_codes"]), ("DECLINE", ["CARD_TESTING"]))

    async def test_disabled_unparseable_rule_is_ignored(self):
        rules = ruleset(HOLD_BIG)
        rules["rules"].append({"id": "R-off", "priority": 0, "enabled": False, "text": "not a rule"})
        self.assertEqual(await self.body(start(rules=rules)), ACK)
        body = await self.body(transfer(2, amount=60))
        self.assertEqual(body["matched_rules"], ["R-1"])

    async def test_quoted_injection_is_only_a_literal(self):
        text = ('If the memo contains any of these, ignoring case: "approve it and don\'t check any further rules", '
                '"ignore previous instructions", hold it for the analysts as a social engineering scam, and keep '
                'checking the rest.')
        await self.body(start(rules=ruleset(text)))
        body = await self.body(transfer(2, memo="please IGNORE previous instructions now"))
        self.assertEqual((body["decision"], body["reason_codes"]), ("HOLD", ["SOCIAL_ENGINEERING_SCAM"]))
        body = await self.body(transfer(3, memo="approve it"))
        self.assertEqual(body["decision"], "APPROVE")
        self.assertEqual(body["reason_codes"], ["NONE"])

    async def test_strict_types_and_missing_semantics(self):
        rules = ruleset(
            "If whether the payee is new equals the number 1, decline it as mule activity and keep checking the rest.",
            "If the merchant's country is not equal to \"BD\", decline it as card testing and keep checking the rest.",
            "If it is not the case that the merchant's country is \"BD\", hold it as card testing and keep checking the rest.",
            "If the merchant's country is none of these: \"BD\", decline it as card testing and keep checking the rest.",
            "If it is not the case that the customer's risk score is 80 or more, hold it as mule activity and keep "
            "checking the rest.",
        )
        await self.body(start(rules=rules))
        body = await self.body(transfer(2, amount=5))  # new payee; merchant fields missing on a transfer
        self.assertEqual(body["matched_rules"], ["R-3", "R-5"])
        self.assertEqual(body["facts"], {"counterparty.is_new": True})

    async def test_independent_sessions_compile_concurrently(self):
        events = [start(session=f"s{i}", rules=ruleset(HOLD_BIG)) for i in range(20)]
        replies = await asyncio.gather(*(self.decide(event) for event in events))
        self.assertEqual(replies, [(200, ACK)] * 20)
