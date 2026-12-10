"""Shared types for wire rules, compiled rules, and validated events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, TypeAlias, TypedDict

Decision: TypeAlias = Literal["APPROVE", "HOLD", "DECLINE"]
Reason: TypeAlias = Literal[
    "ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM",
    "CARD_TESTING", "DORMANT_REACTIVATION", "NONE",
]
Operator: TypeAlias = Literal[
    "eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing",
]
Value: TypeAlias = str | int | bool | None | list["Value"] | dict[str, "Value"]
Payload: TypeAlias = dict[str, Value]
Reply: TypeAlias = tuple[int, dict]

OUTGOING = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
INCOMING = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})


class SpokenDefault(TypedDict):
    decision: Decision
    reason: Reason


class SpokenRule(TypedDict):
    id: str
    priority: int
    enabled: bool
    text: str


class SpokenRuleset(TypedDict):
    version: str
    default: SpokenDefault
    rules: list[SpokenRule]


@dataclass(frozen=True, slots=True)
class Compare:
    fact: str
    op: Operator
    value: Value = None


@dataclass(frozen=True, slots=True)
class All:
    children: tuple[Condition, ...]


@dataclass(frozen=True, slots=True)
class AnyOf:
    children: tuple[Condition, ...]


@dataclass(frozen=True, slots=True)
class Not:
    child: Condition


Condition: TypeAlias = Compare | All | AnyOf | Not


@dataclass(frozen=True, slots=True)
class Outcome:
    decision: Decision
    reason: Reason
    freeze: bool = False


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    priority: int
    enabled: bool
    when: Condition
    then: Outcome
    stop: bool


@dataclass(frozen=True, slots=True)
class CompiledRuleset:
    default: Outcome
    rules: tuple[Rule, ...]


@dataclass(frozen=True, slots=True)
class Event:
    session_id: str
    seq: int
    kind: str
    ts: datetime
    data: Payload
