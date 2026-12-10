"""Replay official HTTP deliveries against the production ASGI application."""

import asyncio
import importlib
import json
import os
from pathlib import Path

from httpx import ASGITransport, AsyncClient
import pytest

from app.rules import same_value

DEFAULT_FIXTURE = Path(__file__).resolve().parents[1] / "Night_Watch_Night_0.json"


def assert_graded(reply, delivery):
    expected = delivery["body"]
    actual = reply.json()
    detail = f"wave={delivery['wave']} seq={delivery['event']['seq']}"
    assert reply.status_code == delivery["status"], (detail, actual)
    if reply.status_code != 200:
        assert same_value(actual, expected), detail
        return
    for field in ("decision", "reason_codes", "matched_rules", "actions", "balance_after"):
        assert same_value(actual.get(field), expected.get(field)), (detail, field, actual)
    facts = actual.get("facts", {})
    assert isinstance(facts, dict), (detail, "facts", actual)
    for name, expected_value in expected.get("facts", {}).items():
        assert name in facts and same_value(facts[name], expected_value), (detail, name, facts)
    if expected.get("facts") is None:
        assert not facts, (detail, facts)
    if "balance_after" in expected and expected["balance_after"] is not None:
        assert isinstance(actual.get("explanation"), str), (detail, "explanation")


async def replay(client, practice):
    deliveries = practice["deliveries"]
    index = 0
    async with asyncio.timeout(8 * len(deliveries)):
        while index < len(deliveries):
            delivery = deliveries[index]
            if delivery["wave"] == "seq":
                result = await client.post("/decide", json=delivery["event"])
                assert_graded(result, delivery)
                index += 1
                continue

            block_id = delivery["block"]
            block = []
            while index < len(deliveries) and deliveries[index].get("block") == block_id:
                block.append(deliveries[index])
                index += 1
            order = practice["waves"][block_id]["order"]
            tasks = []
            for seq in order:
                position = next(i for i, item in enumerate(block) if item["event"]["seq"] == seq)
                item = block.pop(position)
                tasks.append((item, asyncio.create_task(client.post("/decide", json=item["event"]))))
                await asyncio.sleep(0.01)
            assert not block, "The wave order must cover every delivery in the block"
            responses = await asyncio.gather(*(task for _, task in tasks))
            for (item, _), result in zip(tasks, responses):
                assert_graded(result, item)


def test_night0_http_replay():
    if os.getenv("NIGHT_WATCH_REPLAY_NIGHT0") != "1":
        pytest.skip("P02 production compiler required. Set NIGHT_WATCH_REPLAY_NIGHT0=1 to replay.")
    fixture = Path(os.getenv("NIGHT_WATCH_NIGHT0_PATH", DEFAULT_FIXTURE))
    practice = json.loads(fixture.read_text(encoding="utf-8"))
    module_name, app_name = os.getenv("NIGHT_WATCH_ASGI_APP", "app.main:app").split(":", 1)
    app = getattr(importlib.import_module(module_name), app_name)

    async def run():
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://night-watch.test") as client:
                await replay(client, practice)

    asyncio.run(run())


def test_replay_submits_declared_wave_concurrently_in_order():
    from app.main import create_app
    from .support import ACK, FixtureCompiler, start, transfer

    seen = []

    async def observe_request(request):
        seen.append(json.loads(request.content)["seq"])

    def delivery(event, body, block=None):
        wave = "seq" if block is None else "ooo"
        return {"event": event, "status": 200, "wave": wave, "block": block, "body": body}

    payment = {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
    practice = {
        "waves": [{"kind": "ooo", "order": [3, 2]}],
        "deliveries": [
            delivery(start(gap=500), ACK),
            delivery(transfer(2), payment | {"balance_after": 90}, 0),
            delivery(transfer(3), payment | {"balance_after": 80}, 0),
        ],
    }

    async def run():
        app = create_app(FixtureCompiler())
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://night-watch.test",
                event_hooks={"request": [observe_request]},
            ) as client:
                await replay(client, practice)

    asyncio.run(run())
    assert seen == [1, 3, 2]
