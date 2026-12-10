from app.models import All, AnyOf, Compare, Outcome, Rule
from .support import ACK, ApiCase, FixtureCompiler, profile, request, spoken, start, transfer


def verdict(seq, ref_seq, finding="FRAUD", **fields):
    return request(seq, "ANALYST_VERDICT", ref_seq=ref_seq, verdict=finding, **fields)


def recipient_transfer(seq, **fields):
    return transfer(seq, **({
        "customer": profile("customer-b"), "account_id": "account-b", "rail": "NPSB",
        "counterparty": {"account_id": "external", "bank": "bank", "name": "payee", "first_seen": None},
    } | fields))


class TestLedger(ApiCase):
    async def test_internal_capture_release_capacity_and_hour_boundary(self):
        hold = Rule(
            "hold", 1, True, Compare("event.account_id", "eq", "account-a"),
            Outcome("HOLD", "MULE_ACTIVITY"), False,
        )
        client = await self.client_for(FixtureCompiler(hold))
        await self.body(start(rules=spoken([hold]), capacity=1), client=client)
        first = await self.body(transfer(2, amount=25), client=client)
        self.assertEqual((first["decision"], first["balance_after"]), ("HOLD", 75))
        early = await self.body(recipient_transfer(3), client=client)
        self.assertEqual((early["balance_after"], early["reason_codes"]), (0, ["INSUFFICIENT_FUNDS"]))
        self.assertEqual(await self.body(verdict(4, 2, "LEGIT"), client=client), ACK)
        await self.body(verdict(5, 2, "LEGIT"), client=client)
        captured = await self.body(recipient_transfer(6, amount=20), client=client)
        self.assertEqual(captured["balance_after"], 5)
        capacity = await self.body(transfer(7, amount=15), client=client)
        self.assertEqual(
            (capacity["decision"], capacity["balance_after"], capacity["reason_codes"], capacity["matched_rules"]),
            ("APPROVE", 60, ["HOLD_CAPACITY_EXCEEDED"], ["hold"]),
        )
        immediate = await self.body(recipient_transfer(8, amount=20), client=client)
        self.assertEqual((immediate["decision"], immediate["balance_after"]), ("APPROVE", 0))
        second = await self.body(transfer(9, amount=30, seconds=3600), client=client)
        self.assertEqual((second["decision"], second["balance_after"]), ("HOLD", 30))
        await self.body(verdict(10, 9, seconds=3601), client=client)
        await self.body(verdict(11, 9, seconds=3602), client=client)
        await self.body(verdict(12, 999, seconds=3603), client=client)
        third = await self.body(transfer(13, seconds=3604), client=client)
        self.assertEqual((third["balance_after"], third["reason_codes"]), (50, ["HOLD_CAPACITY_EXCEEDED"]))

    async def test_verdicts_confirm_transfer_payees_after_any_decision(self):
        probe = Rule(
            "seen", 1, True, Compare("counterparty.confirmed_fraud", "eq", True),
            Outcome("DECLINE", "MULE_ACTIVITY"), False,
        )
        client = await self.client_for(FixtureCompiler(probe))
        await self.body(start(rules=spoken([probe]), balance=40), client=client)
        self.assertEqual((await self.body(transfer(2, amount=100), client=client))["decision"], "DECLINE")
        await self.body(verdict(3, 2), client=client)
        declined = await self.body(transfer(4), client=client)
        self.assertEqual((declined["decision"], declined["facts"]), ("DECLINE", {"counterparty.confirmed_fraud": True}))
        external = transfer(5)["counterparty"] | {"account_id": "external"}
        approved = await self.body(transfer(5, rail="BEFTN", counterparty=external), client=client)
        self.assertEqual((approved["decision"], approved["facts"]), ("APPROVE", {"counterparty.confirmed_fraud": False}))
        await self.body(verdict(6, 5), client=client)
        later = await self.body(transfer(7, rail="BEFTN", counterparty=external), client=client)
        self.assertEqual((later["balance_after"], later["facts"]), (30, {"counterparty.confirmed_fraud": True}))

    async def test_freeze_precedence_and_incoming_money(self):
        freeze = Rule("freeze", 1, True, All(()), Outcome("DECLINE", "MULE_ACTIVITY", True), True)
        client = await self.client_for(FixtureCompiler(freeze))
        await self.body(start(rules=spoken([freeze]), balance=10), client=client)
        trigger = await self.body(transfer(2), client=client)
        self.assertEqual(trigger["actions"], [{"type": "FREEZE", "account_id": "account-a"}])
        for seq, kind, fields in [
            (3, "SALARY_CREDIT", {"source": "Employer"}),
            (4, "REMITTANCE_IN", {"source_country": "MY"}),
        ]:
            credit = await self.body(request(
                seq, kind, customer=profile(), account_id="account-a", amount=5, **fields,
            ), client=client)
            self.assertEqual((credit["decision"], credit["balance_after"]), ("APPROVE", seq * 5))
            self.assertNotIn("facts", credit)
        frozen = await self.body(transfer(5, amount=500), client=client)
        self.assertEqual((frozen["reason_codes"], frozen["balance_after"]), (["ACCOUNT_FROZEN"], 20))
        self.assertEqual((frozen["matched_rules"], frozen["actions"]), ([], []))

    async def test_update_reads_declined_and_held_history_and_ignores_extra_fields(self):
        probe = Rule(
            "out-history", 5, True, AnyOf((
                Compare("f.out_count_10m", "eq", 2), Compare("f.dev_big_60m", "eq", 1),
                Compare("f.last_memo", "eq", "some prior memo"),
            )), Outcome("APPROVE", "NONE"), False,
        )
        client = await self.client_for(FixtureCompiler(probe))
        await self.body(start(rules=spoken(decision="HOLD")), client=client)
        declined = await self.body(transfer(2, amount=200, memo="earliest memo"), client=client)
        self.assertEqual(declined["reason_codes"], ["INSUFFICIENT_FUNDS"])
        held = await self.body(transfer(3, memo="some prior memo"), client=client)
        self.assertEqual(held["decision"], "HOLD")
        await self.body(request(4, "RULES_UPDATE", rules=spoken([probe])), client=client)
        fresh = await self.body(transfer(5, card_id="extra", txn={"risk": 99}), client=client)
        self.assertEqual(fresh["facts"], {
            "f.out_count_10m": 2, "f.dev_big_60m": 0, "f.last_memo": "some prior memo",
        })
        self.assertEqual((fresh["decision"], fresh["balance_after"]), ("APPROVE", 80))
