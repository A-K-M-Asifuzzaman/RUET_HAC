"""Translation boundary. Implement Compiler in P02 and inject it via create_app."""

from copy import deepcopy
from typing import Protocol, get_args

from .models import (
    All, AnyOf, Compare, CompiledRuleset, Condition, Decision, Not, Operator, Outcome,
    Reason, Rule, SpokenRuleset,
)


class CompilationError(ValueError):
    """A complete spoken ruleset could not be translated."""


class Compiler(Protocol):
    async def compile(self, ruleset: SpokenRuleset) -> CompiledRuleset: ...


def supplied_default(ruleset: SpokenRuleset) -> Outcome:
    default = ruleset["default"]
    return Outcome(default["decision"], default["reason"])


class UnavailableCompiler:
    async def compile(self, ruleset: SpokenRuleset) -> CompiledRuleset:
        if ruleset["rules"]:
            raise CompilationError("Spoken-rule compiler is pending P02")
        return CompiledRuleset(supplied_default(ruleset), ())


def valid_outcome(outcome: Outcome) -> bool:
    return (
        isinstance(outcome, Outcome)
        and outcome.decision in get_args(Decision)
        and outcome.reason in get_args(Reason)
        and type(outcome.freeze) is bool
        and (not outcome.freeze or outcome.decision == "DECLINE")
    )


def valid_value(value: object) -> bool:
    if type(value) is list:
        return all(valid_value(element) for element in value)
    if type(value) is dict:
        return all(type(key) is str and valid_value(item) for key, item in value.items())
    return value is None or type(value) in (str, int, bool)


def valid_condition(node: Condition) -> bool:
    match node:
        case Compare(fact, op, value):
            return type(fact) is str and op in get_args(Operator) and valid_value(value)
        case All(children) | AnyOf(children):
            return type(children) is tuple and all(valid_condition(child) for child in children)
        case Not(child):
            return valid_condition(child)
        case _:
            return False


async def compile_rules(compiler: Compiler, spoken: SpokenRuleset) -> CompiledRuleset:
    compiled = await compiler.compile(deepcopy(spoken))
    if (
        not isinstance(compiled, CompiledRuleset)
        or not valid_outcome(compiled.default)
        or compiled.default != supplied_default(spoken)
        or type(compiled.rules) is not tuple
    ):
        raise CompilationError("Compiler returned an invalid ruleset or changed its default")
    expected = {rule["id"]: (rule["priority"], rule["enabled"]) for rule in spoken["rules"]}
    for rule in compiled.rules:
        if (
            not isinstance(rule, Rule) or type(rule.id) is not str
            or type(rule.priority) is not int or type(rule.enabled) is not bool
            or (rule.priority, rule.enabled) != expected.pop(rule.id, None)
            or type(rule.stop) is not bool
            or not valid_outcome(rule.then)
            or not valid_condition(rule.when)
        ):
            raise CompilationError("Compiler returned an invalid rule or changed its metadata")
    if expected:
        raise CompilationError("Compiler omitted a rule")
    return deepcopy(compiled)
