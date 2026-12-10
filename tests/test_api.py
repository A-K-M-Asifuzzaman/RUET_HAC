import asyncio

from app.compiler import CompilationError, supplied_default
from app.models import All, CompiledRuleset, Outcome, Rule
from .support import ACK, ApiCase, FixtureCompiler, request, spoken, start, transfer


class TestApi(ApiCase):
    async def test_health_and_routes(self):
        response = await self.client.get("/health")
        self.assertEqual((response.status_code, response.json()), (200, {"status": "ok"}))
        self.assertEqual((await self.client.get("/docs")).status_code, 404)
        self.assertEqual((await self.client.get("/decide")).status_code, 405)

    async def test_invalid_json(self):
        for data in (b"{", b"[]", b"null", b"true", b"42", b'{"x":NaN}', b"\xff"):
            with self.subTest(data=data):
                response = await self.client.post("/decide", content=data)
                self.assertEqual((response.status_code, response.json()), (400, {"error": "MALFORMED_JSON"}))

    async def test_envelope_errors(self):
        good = start()
        errors = [
            ({}, "MISSING_FIELD"), (good | {"session_id": None}, "MISSING_FIELD"),
            (good | {"seq": True}, "INVALID_FIELD"), (good | {"seq": 0}, "INVALID_FIELD"),
            (good | {"seq": 2}, "INVALID_FIELD"), (good | {"type": 12}, "INVALID_FIELD"),
            (good | {"type": "BANANA"}, "UNKNOWN_TYPE"),
            (good | {"ts": "2026-02-30T00:00:00+06:00"}, "INVALID_FIELD"),
            (good | {"received_at": "2026-12-11T00:00:01Z"}, "INVALID_FIELD"),
            (transfer(2), "UNKNOWN_SESSION"),
        ]
        for event, code in errors:
            with self.subTest(code=code, event=event):
                self.assertEqual(await self.decide(event), (400, {"error": code}))

    async def test_invalid_event_does_not_consume_sequence(self):
        self.assertEqual(await self.body(start()), ACK)
        good = transfer(2)
        counterparty = good["counterparty"]
        errors = [
            ({"amount": True}, "INVALID_FIELD"), ({"amount": 2.0}, "INVALID_FIELD"),
            ({"amount": -1}, "INVALID_FIELD"), ({"amount": None}, "MISSING_FIELD"),
            ({"customer": []}, "INVALID_FIELD"), ({"rail": "CASH"}, "INVALID_FIELD"),
            ({"memo": 7}, "INVALID_FIELD"), ({"account_id": "missing"}, "UNKNOWN_ACCOUNT"),
            ({"counterparty": counterparty | {"account_id": "missing"}}, "UNKNOWN_ACCOUNT"),
            ({"counterparty": counterparty | {"first_seen": "2026-02-29"}}, "INVALID_FIELD"),
            ({"counterparty": {key: value for key, value in counterparty.items() if key != "first_seen"}},
             "MISSING_FIELD"),
        ]
        future = asyncio.create_task(self.decide(request(3, "SESSION_END")))
        for fields, code in errors:
            with self.subTest(fields=fields):
                self.assertEqual(await self.decide(good | fields), (400, {"error": code}))
        self.assertEqual((await self.body(good | {"memo": None}))["balance_after"], 90)
        self.assertEqual(await future, (200, ACK))

    async def test_duplicate_payload_order_strict_types_and_extras(self):
        await self.body(start())
        event = transfer(2, extra={"args": [True, {"nested": [9, None]}]})
        first = await self.decide(event)
        self.assertEqual(await self.decide(dict(reversed(list(event.items())))), first)
        self.assertEqual(await self.decide(event | {"extra": {"args": [1, {"nested": [9, None]}]}}),
                         (409, {"error": "PAYLOAD_MISMATCH"}))
        await self.body(request(3, "SESSION_END"))
        self.assertEqual(await self.decide(event), first)
        self.assertEqual(await self.decide(request(3, "SESSION_END")), (200, ACK))

    async def test_failed_start_and_update_replay(self):
        async with asyncio.timeout(1):
            client = await self.client_for(FixtureCompiler())
            broken = spoken(decision="HOLD")
            broken["rules"] = [{"id": "untranslated", "text": "Unknown", "priority": 0, "enabled": True}]
            opening = start(rules=broken)
            error = (422, {"error": "COMPILATION_FAILED"})
            self.assertEqual(await self.decide(opening, client=client), error)
            self.assertEqual(await self.decide(opening, client=client), error)
            first = await self.body(transfer(2), client=client)
            self.assertEqual((first["decision"], first["balance_after"], first["facts"]), ("HOLD", 90, {}))
            update = request(3, "RULES_UPDATE", rules=spoken(decision="DECLINE"))
            self.assertEqual(await self.body(update, client=client), ACK)
            bad_update = request(4, "RULES_UPDATE", rules=broken)
            self.assertEqual(await self.decide(bad_update, client=client), error)
            self.assertEqual(await self.decide(bad_update, client=client), error)
            later = await self.body(transfer(5), client=client)
            self.assertEqual((later["decision"], later["balance_after"]), ("DECLINE", 90))

    async def test_invalid_compiler_return_is_compilation_failure(self):
        class BrokenCompiler:
            async def compile(self, ruleset):
                return CompiledRuleset(Outcome("DECLINE", "NONE"), ())

        client = await self.client_for(BrokenCompiler())
        self.assertEqual(await self.decide(start(), client=client), (422, {"error": "COMPILATION_FAILED"}))
        self.assertEqual((await self.body(transfer(2), client=client))["decision"], "APPROVE")

    async def test_canceled_request_leaves_shared_work_alive(self):
        class SlowCompiler:
            def __init__(self):
                self.entered = asyncio.Event()
                self.release = asyncio.Event()

            async def compile(self, ruleset):
                if ruleset["version"] == "slow":
                    self.entered.set()
                    await self.release.wait()
                    raise CompilationError()
                return CompiledRuleset(supplied_default(ruleset), ())

        slow = SlowCompiler()
        client = await self.client_for(slow)
        async with asyncio.timeout(2):
            opening = start(rules=spoken(version="slow"))
            first = asyncio.create_task(self.decide(opening, client=client))
            await slow.entered.wait()
            duplicate = asyncio.create_task(self.decide(opening, client=client))
            self.assertEqual(await self.body(start("second-night"), client=client), ACK)
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            slow.release.set()
            self.assertEqual(await duplicate, (422, {"error": "COMPILATION_FAILED"}))
            self.assertEqual((await self.body(transfer(2), client=client))["balance_after"], 90)

    async def test_out_of_order_burst_and_in_flight_conflict(self):
        await self.body(start(balance=100, gap=500))
        delayed = asyncio.create_task(self.decide(transfer(3)))
        await asyncio.sleep(0.01)
        duplicate = asyncio.create_task(self.decide(transfer(3)))
        self.assertFalse(delayed.done())
        self.assertEqual(await self.decide(transfer(3, amount=9)), (409, {"error": "PAYLOAD_MISMATCH"}))
        burst = [asyncio.create_task(self.body(transfer(seq))) for seq in reversed(range(4, 32))]
        first = await self.body(transfer(2))
        self.assertEqual(first["balance_after"], 90)
        third = await delayed
        self.assertEqual(third, await duplicate)
        self.assertEqual(third[1]["balance_after"], 80)
        results = list(reversed(await asyncio.gather(*burst)))
        self.assertEqual([result["balance_after"] for result in results], [max(0, 100 - i * 10) for i in range(3, 31)])
        self.assertEqual(results[-1]["reason_codes"], ["INSUFFICIENT_FUNDS"])

    async def test_gap_expiry_skips_only_unseen_slots_and_replays_after_end(self):
        await self.body(start(gap=40))
        clock = asyncio.get_running_loop()
        began = clock.time()
        fourth, last = await asyncio.gather(self.decide(transfer(4)), self.decide(request(7, "SESSION_END")))
        self.assertGreaterEqual(clock.time() - began, 0.04)
        self.assertEqual(fourth[1]["balance_after"], 90)
        self.assertEqual(last, (200, ACK))
        for seq in (2, 3, 5, 6):
            self.assertEqual(await self.decide(transfer(seq)), (409, {"error": "STALE_SEQ"}))
        self.assertEqual(await self.decide(transfer(4)), fourth)

    async def test_same_sequences_are_isolated(self):
        await asyncio.gather(self.body(start(balance=81)), self.body(start("second", balance=23)))
        left, right = await asyncio.gather(self.body(transfer(2)), self.body(transfer(2, "second")))
        self.assertEqual((left["balance_after"], right["balance_after"]), (71, 13))
