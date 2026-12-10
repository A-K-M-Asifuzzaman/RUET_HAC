"""Serialize each night independently and replay the first reply for each sequence."""

import asyncio
from dataclasses import dataclass
import logging

from .compiler import Compiler, compile_rules, supplied_default
from .ledger import Ledger, ack
from .models import CompiledRuleset, Event, Reply
from .rules import ActiveRules, same_value

logger = logging.getLogger(__name__)


def error(status: int, code: str) -> Reply:
    return status, {"error": code}


@dataclass(slots=True)
class Pending:
    event: Event
    payload: dict
    arrived: float
    reply: asyncio.Future[Reply]


@dataclass(slots=True)
class Completed:
    payload: dict
    reply: Reply


class Session:
    def __init__(self, start: Event, compiler: Compiler):
        config = start.data["config"]
        self.compiler = compiler
        self.gap_timeout = config["gap_timeout_ms"] / 1000
        self.ledger = Ledger(config["accounts"], config["hold_capacity_per_hour"])
        self.rules = ActiveRules(CompiledRuleset(supplied_default(config["rules"]), ()))
        self.next_seq = 1
        self.closed = False
        self.pending: dict[int, Pending] = {}
        self.completed: dict[int, Completed] = {}
        self.task: asyncio.Task[None] | None = None
        self.timer: asyncio.TimerHandle | None = None
        self.loop = asyncio.get_running_loop()

    async def submit(self, event: Event, payload: dict) -> Reply:
        seq = event.seq
        if seq in self.completed:
            cached = self.completed[seq]
            if not same_value(payload, cached.payload):
                return error(409, "PAYLOAD_MISMATCH")
            return cached.reply
        if seq in self.pending:
            pending = self.pending[seq]
            if not same_value(payload, pending.payload):
                return error(409, "PAYLOAD_MISMATCH")
            return await asyncio.shield(pending.reply)
        if seq < self.next_seq:
            return error(409, "STALE_SEQ")
        if self.closed:
            return error(400, "UNKNOWN_SESSION")
        if not self.ledger.accounts_known(event):
            return error(400, "UNKNOWN_ACCOUNT")
        if self.task is None:
            self.advance_gap()
            if seq < self.next_seq:
                return error(409, "STALE_SEQ")
        reply = self.loop.create_future()
        self.pending[seq] = Pending(event, payload, self.loop.time(), reply)
        self.schedule()
        return await asyncio.shield(reply)

    def advance_gap(self) -> None:
        """Skip the missing slots before the earliest buffered sequence when due."""
        if self.pending and self.next_seq not in self.pending:
            deadline = min(item.arrived for item in self.pending.values()) + self.gap_timeout
            if self.loop.time() >= deadline:
                self.next_seq = min(self.pending)

    def gap_elapsed(self) -> None:
        self.advance_gap()
        self.schedule()

    def schedule(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        if self.task is None:
            self.task = self.loop.create_task(self.drain())

    async def drain(self) -> None:
        try:
            while self.pending:
                self.advance_gap()
                seq = self.next_seq
                if seq not in self.pending:
                    deadline = min(item.arrived for item in self.pending.values()) + self.gap_timeout
                    self.timer = self.loop.call_at(deadline, self.gap_elapsed)
                    return
                item = self.pending[seq]
                reply = await self.process(item.event)
                self.completed[seq] = Completed(item.payload, reply)
                del self.pending[seq]
                self.next_seq += 1
                item.reply.set_result(reply)
                if self.closed:
                    for after_end in self.pending.values():
                        after_end.reply.set_result(error(400, "UNKNOWN_SESSION"))
                    self.pending.clear()
        finally:
            self.task = None

    async def process(self, event: Event) -> Reply:
        if event.kind in {"SESSION_START", "RULES_UPDATE"}:
            data = event.data["config"] if event.kind == "SESSION_START" else event.data
            try:
                self.rules = ActiveRules(await compile_rules(self.compiler, data["rules"]))
            except Exception:
                # Compiler errors may contain provider details or untrusted rule text.
                logger.warning("Ruleset compilation failed")
                self.ledger.history.append(event)
                return error(422, "COMPILATION_FAILED")
        if event.kind == "SESSION_END":
            self.closed = True
        return 200, self.ledger.apply(event, self.rules)

    async def stop(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        for item in self.pending.values():
            item.reply.cancel()


class Coordinator:
    def __init__(self, compiler: Compiler):
        self.compiler = compiler
        self.sessions: dict[str, Session] = {}

    async def submit(self, event: Event, payload: dict) -> Reply:
        session = self.sessions.get(event.session_id)
        if session is None:
            if event.kind != "SESSION_START":
                return error(400, "UNKNOWN_SESSION")
            session = Session(event, self.compiler)
            self.sessions[event.session_id] = session
        return await session.submit(event, payload)

    async def stop(self) -> None:
        await asyncio.gather(*(session.stop() for session in self.sessions.values()))
