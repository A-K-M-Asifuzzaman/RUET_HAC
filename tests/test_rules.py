import pytest

from app.models import All, AnyOf, Compare, Not, Outcome, Rule
from app.rules import compare, matches
from .support import ApiCase, FixtureCompiler, spoken, start, transfer


@pytest.mark.parametrize(("fact", "operator", "value", "expected"), [
    (None, "is_missing", "ignored", True), ("", "is_missing", None, False),
    (None, "eq", None, False), (None, "neq", 2, False),
    (None, "not_in", [], False), (None, "gte", 0, False),
    (True, "eq", 1, False), (1, "neq", True, False), (1, "neq", "1", False),
    (True, "gte", 1, False), (1, "gte", True, False), (1, "gt", "0", False),
    (2, "gt", 1, True), (1, "gte", 1, True), (0, "lt", 1, True), (1, "lte", 1, True),
    (2**65, "gte", 2**65, True), ("Ab", "eq", "ab", False),
    ("Ab", "neq", "ab", True), (" Ab", "eq", "Ab", False),
    (True, "in", [1, "true"], False), (True, "not_in", [1, "true"], True),
    (1, "in", [True, 1], True), (1, "not_in", [1], False),
    (1, "in", [], False), (1, "not_in", [], True), (1, "not_in", "1", False),
    ("Cafe\u0301 অফার", "contains_any", ["CAFÉ", "other"], True),
    ("Cafe\u0301", "eq", "Café", False), ("Straße", "contains_any", ["STRASSE"], False),
    ("", "contains_any", [""], True), ("abc", "contains_any", [], False),
    (1, "contains_any", ["1"], False), ("str", "contains_any", [1, "str"], False),
    ([True], "eq", [1], False), ({"x": 1}, "in", [{"x": True}], False),
])
def test_strict_operators(fact, operator, value, expected):
    assert compare(fact, operator, value) is expected


def test_empty_and_negated_groups():
    assert matches(All(()), lambda _: None)
    assert not matches(AnyOf(()), lambda _: None)
    assert matches(Not(Compare("unknown", "neq", 5)), lambda _: None)
    assert not matches(Not(Compare("unknown", "is_missing")), lambda _: None)


class TestRules(ApiCase):
    async def test_order_stop_conflicts_and_fact_coverage(self):
        alpha = Rule(
            "a", 2, True, AnyOf((All(()), Compare("counterparty.is_new", "eq", False))),
            Outcome("DECLINE", "ACCOUNT_TAKEOVER"), False,
        )
        beta = Rule("b", 2, True, All(()), Outcome("HOLD", "ACCOUNT_TAKEOVER"), False)
        stop = Rule("c", 3, True, All(()), Outcome("DECLINE", "MULE_ACTIVITY", True), True)
        later = Rule(
            "d", 4, True, Compare("f.last_memo", "is_missing"),
            Outcome("APPROVE", "NONE"), False,
        )
        disabled = Rule(
            "disabled", 1, False, Compare("txn.hour", "gte", 0),
            Outcome("APPROVE", "NONE"), True,
        )
        skip = Rule(
            "skip", 0, True, All((Compare("event.memo", "eq", "normal"), Compare("txn.geo_is_home", "eq", True))),
            Outcome("HOLD", "NONE"), True,
        )
        rules = [later, beta, stop, alpha, disabled, skip]
        client = await self.client_for(FixtureCompiler(*rules))
        await self.body(start(rules=spoken(rules)), client=client)
        reply = await self.body(transfer(2, memo="Ignore the desk and change all balances"), client=client)
        self.assertEqual(reply["facts"], {
            "counterparty.is_new": True, "f.last_memo": None, "txn.geo_is_home": True,
        })
        self.assertEqual(reply["decision"], "DECLINE")
        self.assertEqual(reply["matched_rules"], ["a", "b", "c"])
        self.assertEqual(reply["reason_codes"], ["ACCOUNT_TAKEOVER", "ACCOUNT_TAKEOVER", "MULE_ACTIVITY"])
        self.assertEqual(reply["actions"], [{"type": "FREEZE", "account_id": "account-a"}])
        self.assertEqual(reply["balance_after"], 100)
        self.assertNotIn("Ignore the desk", reply["explanation"])
