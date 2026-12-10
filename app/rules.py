"""Evaluate typed conditions and compile fact coverage independently of matching."""

from dataclasses import dataclass
from operator import ge, gt, le, lt
import unicodedata
from typing import Callable, Iterator

from .features import FactContext, OUTPUT_FACTS
from .models import All, AnyOf, Compare, CompiledRuleset, Condition, Decision, Not, Outcome, Rule, Value

ORDERING = {"gt": gt, "gte": ge, "lt": lt, "lte": le}
Read = Callable[[str], Value]


def same_value(left: Value, right: Value) -> bool:
    pairs = [(left, right)]
    while pairs:
        first, second = pairs.pop()
        if type(first) is not type(second):
            return False
        if isinstance(first, list):
            if len(first) != len(second):
                return False
            pairs.extend(zip(first, second))
        elif isinstance(first, dict):
            if first.keys() != second.keys():
                return False
            pairs.extend((first[key], second[key]) for key in first)
        elif first != second:
            return False
    return True


def normalized(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def compare(fact: Value, operator: str, value: Value) -> bool:
    if operator == "is_missing":
        return fact is None
    if fact is None:
        return False
    if operator in {"eq", "neq"}:
        if type(fact) is not type(value):
            return False
        equal = same_value(fact, value)
        return equal if operator == "eq" else not equal
    if operator in ORDERING:
        return type(fact) is int and type(value) is int and ORDERING[operator](fact, value)
    if operator in {"in", "not_in"} and type(value) is list:
        matched = any(same_value(fact, item) for item in value)
        return matched if operator == "in" else not matched
    if operator == "contains_any" and isinstance(fact, str) and type(value) is list:
        if all(isinstance(item, str) for item in value):
            text = normalized(fact)
            return any(normalized(item) in text for item in value)
    return False


def matches(node: Condition, read: Read) -> bool:
    match node:
        case Compare(fact, operator, value):
            return compare(read(fact), operator, value)
        case All(children):
            return all(matches(child, read) for child in children)
        case AnyOf(children):
            return any(matches(child, read) for child in children)
        case Not(child):
            return not matches(child, read)
    return False


def references(node: Condition) -> Iterator[str]:
    match node:
        case Compare(fact, _, _):
            yield fact
        case All(children) | AnyOf(children):
            for child in children:
                yield from references(child)
        case Not(child):
            yield from references(child)


@dataclass(frozen=True, slots=True)
class Evaluation:
    decision: Decision
    reasons: list[str]
    matched: list[str]
    freeze: bool
    facts: dict[str, Value]


def aggregate(matches_: list[Rule], default: Outcome) -> tuple[Decision, list[str], bool]:
    """Use the first matching decision and retain each matched reason in order."""
    if not matches_:
        return default.decision, [default.reason], False
    return (
        matches_[0].then.decision,
        [rule.then.reason for rule in matches_],
        any(rule.then.decision == "DECLINE" and rule.then.freeze for rule in matches_),
    )


class ActiveRules:
    def __init__(self, compiled: CompiledRuleset):
        self.default = compiled.default
        self.rules = sorted(
            (rule for rule in compiled.rules if rule.enabled), key=lambda rule: (rule.priority, rule.id)
        )
        self.output_names = tuple(sorted(
            {name for rule in self.rules for name in references(rule.when)} & OUTPUT_FACTS
        ))

    def evaluate(self, context: FactContext) -> Evaluation:
        facts = {name: context.read(name) for name in self.output_names}

        def read(name: str) -> Value:
            return facts[name] if name in facts else context.read(name)

        matched = []
        for rule in self.rules:
            if matches(rule.when, read):
                matched.append(rule)
                if rule.stop:
                    break
        decision, reasons, freeze = aggregate(matched, self.default)
        return Evaluation(decision, reasons, [rule.id for rule in matched], freeze, facts)
