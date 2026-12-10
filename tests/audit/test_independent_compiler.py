"""Independent adversarial compiler verification suite (P03).

Evaluates the production RuleCompiler against the frozen 249-case gold suite
authored strictly from Night_Watch_Problem_Statement.pdf and
Night_Watch_Rule_Language.pdf before inspecting any compiler code or existing
compiler tests.
"""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
import hashlib
import itertools
import json
from pathlib import Path
import unicodedata
import pytest

from app.compiler import CompilationError, compile_rules
from app.models import All, AnyOf, Compare, Condition, Not, Outcome, Rule
from app.translator import RuleCompiler

from .build_frozen_gold_suite import ALL_KEYWORDS, BUILTIN_FACTS, EVENT_FIELDS, FEATURES

FROZEN_PATH = Path(__file__).parent / "frozen_gold_cases.json"
EXPECTED_SHA256 = "be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45"

MISSING = object()
NON_EVENT_KEYWORDS = BUILTIN_FACTS | FEATURES
TRANSFER_ONLY_BUILTINS = {
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}


def load_frozen_cases() -> list[dict]:
    raw = FROZEN_PATH.read_text(encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert digest == EXPECTED_SHA256, f"Frozen gold suite mutated! {digest} != {EXPECTED_SHA256}"
    return json.loads(raw)["cases"]


def ast_to_dict(node: Condition) -> dict:
    if isinstance(node, Compare):
        return {"fact": node.fact, "op": node.op, "value": node.value}
    if isinstance(node, All):
        return {"all": [ast_to_dict(c) for c in node.children]}
    if isinstance(node, AnyOf):
        return {"any": [ast_to_dict(c) for c in node.children]}
    if isinstance(node, Not):
        return {"not": ast_to_dict(node.child)}
    raise TypeError(f"Unexpected AST node: {node!r}")


def dict_to_ast(d: dict) -> Condition:
    if "fact" in d:
        return Compare(d["fact"], d["op"], d.get("value"))
    if "all" in d:
        return All(tuple(dict_to_ast(c) for c in d["all"]))
    if "any" in d:
        return AnyOf(tuple(dict_to_ast(c) for c in d["any"]))
    if "not" in d:
        return Not(dict_to_ast(d["not"]))
    raise ValueError(f"Bad condition dict: {d!r}")


def collect_leaf_facts(node: Condition) -> set[str]:
    if isinstance(node, Compare):
        return {node.fact}
    if isinstance(node, (All, AnyOf)):
        out: set[str] = set()
        for c in node.children:
            out |= collect_leaf_facts(c)
        return out
    if isinstance(node, Not):
        return collect_leaf_facts(node.child)
    return set()


def _strict_eq(a: object, b: object) -> bool:
    return type(a) is type(b) and a == b


def eval_condition(node: Condition, env: dict[str, object]) -> bool:
    """Independent reference evaluator implementing Rule Language §1.3–§1.4."""
    if isinstance(node, All):
        return all(eval_condition(c, env) for c in node.children)
    if isinstance(node, AnyOf):
        return any(eval_condition(c, env) for c in node.children)
    if isinstance(node, Not):
        return not eval_condition(node.child, env)
    assert isinstance(node, Compare)
    fact_name = node.fact
    # Anything not in the keyword table is always missing (Rule Language §1.5)
    if fact_name not in ALL_KEYWORDS:
        val = MISSING
    else:
        val = env.get(fact_name, MISSING)
    is_miss = val is MISSING or val is None
    op = node.op
    target = node.value
    if op == "is_missing":
        return is_miss
    if is_miss:
        return False
    if op == "eq":
        return _strict_eq(val, target)
    if op == "neq":
        return type(val) is type(target) and val != target
    if op in ("gt", "gte", "lt", "lte"):
        if type(val) is not int or type(target) is not int:
            return False
        if op == "gt":
            return val > target
        if op == "gte":
            return val >= target
        if op == "lt":
            return val < target
        return val <= target
    if op == "in":
        if type(target) is not list:
            return False
        return any(_strict_eq(val, item) for item in target)
    if op == "not_in":
        if type(target) is not list:
            return False
        return not any(_strict_eq(val, item) for item in target)
    if op == "contains_any":
        if type(val) is not str or type(target) is not list:
            return False
        hay = unicodedata.normalize("NFC", val).lower()
        for item in target:
            if type(item) is str:
                needle = unicodedata.normalize("NFC", item).lower()
                if needle in hay:
                    return True
        return False
    raise ValueError(f"Unknown op: {op}")


def _domain_for_fact(fact: str, nodes: list[Compare]) -> list[object]:
    """Generate a finite representative test domain for a fact across both ASTs."""
    vals: list[object] = [MISSING, None]
    nums: set[int] = set()
    strs: set[str] = set()
    bools = False
    for n in nodes:
        if n.fact != fact:
            continue
        v = n.value
        items = v if isinstance(v, list) else [v]
        for item in items:
            if type(item) is int:
                nums.update({item - 1, item, item + 1})
            elif type(item) is str:
                strs.add(item)
                strs.add(item.upper())
                strs.add(item.lower())
                strs.add(f"xx{item}yy")
                strs.add(f" {item} ")
            elif type(item) is bool:
                bools = True
    if fact in {"counterparty.is_new", "counterparty.confirmed_fraud", "txn.geo_is_home", "event.success"}:
        bools = True
    if bools:
        vals.extend([True, False])
    if nums:
        vals.extend(sorted(nums))
    else:
        vals.extend([0, 1])
    if strs:
        vals.extend(sorted(strs))
        vals.add if False else vals.extend(["", "__other__"])
    else:
        vals.extend(["", "__other__"])
    # Deduplicate preserving type distinction
    dedup: list[object] = []
    seen: set[tuple[type, object]] = set()
    for x in vals:
        key = (type(x), x)
        if key not in seen:
            seen.add(key)
            dedup.append(x)
    return dedup


def _collect_compares(node: Condition) -> list[Compare]:
    if isinstance(node, Compare):
        return [node]
    if isinstance(node, (All, AnyOf)):
        out: list[Compare] = []
        for c in node.children:
            out.extend(_collect_compares(c))
        return out
    if isinstance(node, Not):
        return _collect_compares(node.child)
    return []


def exact_ast_equal(exp: Condition, act: Condition) -> bool:
    """Exact structural equality (treating __UNDEFINED__ as any non-keyword fact)."""
    if type(exp) is not type(act):
        return False
    if isinstance(exp, Compare) and isinstance(act, Compare):
        if exp.op != act.op:
            return False
        if exp.fact == "__UNDEFINED__":
            if act.fact in ALL_KEYWORDS:
                return False
        elif exp.fact != act.fact:
            return False
        if exp.op == "is_missing":
            return True
        if type(exp.value) is list and type(act.value) is list:
            return len(exp.value) == len(act.value) and all(
                _strict_eq(a, b) for a, b in zip(exp.value, act.value)
            )
        return _strict_eq(exp.value, act.value)
    if isinstance(exp, (All, AnyOf)) and isinstance(act, (All, AnyOf)):
        return len(exp.children) == len(act.children) and all(
            exact_ast_equal(a, b) for a, b in zip(exp.children, act.children)
        )
    if isinstance(exp, Not) and isinstance(act, Not):
        return exact_ast_equal(exp.child, act.child)
    return False


def semantically_equivalent(exp_rule: dict, act_rule: Rule) -> tuple[bool, str]:
    """Check grading-level semantic equivalence between expected and actual compiled rules."""
    exp_then = exp_rule["then"]
    act_then = act_rule.then
    if (
        exp_then["decision"] != act_then.decision
        or exp_then["reason"] != act_then.reason
        or bool(exp_then.get("freeze", False)) != bool(act_then.freeze)
    ):
        return False, f"outcome mismatch: expected={exp_then}, actual={act_then}"
    if exp_rule["stop"] != act_rule.stop:
        return False, f"stop mismatch: expected={exp_rule['stop']}, actual={act_rule.stop}"

    exp_when = dict_to_ast(exp_rule["when"])
    act_when = act_rule.when

    # 1. Non-event known facts echoed in response.facts MUST match exactly!
    exp_facts = collect_leaf_facts(exp_when)
    act_facts = collect_leaf_facts(act_when)
    exp_echoed = exp_facts & NON_EVENT_KEYWORDS
    act_echoed = act_facts & NON_EVENT_KEYWORDS
    if exp_echoed != act_echoed:
        return False, f"echoed facts mismatch: expected={sorted(exp_echoed)}, actual={sorted(act_echoed)}"

    # 2. Check if an expected __UNDEFINED__ was silently mapped to a registered keyword
    if "__UNDEFINED__" in exp_facts:
        # Check if any registered keyword appeared that wasn't expected
        unexpected_kw = (act_facts & ALL_KEYWORDS) - (exp_facts & ALL_KEYWORDS)
        if unexpected_kw:
            return False, f"undefined fact mapped to registered keyword(s): {sorted(unexpected_kw)}"

    # 3. Exhaustive/bounded domain truth-table equivalence
    known_facts = sorted((exp_facts | act_facts) & ALL_KEYWORDS)
    compares = _collect_compares(exp_when) + _collect_compares(act_when)
    domains = [_domain_for_fact(f, compares) for f in known_facts]

    # Cap Cartesian product size if many facts exist in one rule
    total = 1
    for d in domains:
        total *= len(d)
    if total > 25000:
        # Trim domains to critical values only
        trimmed = []
        for f, d in zip(known_facts, domains):
            trimmed.append(d[:6])
        domains = trimmed

    for combo in itertools.product(*domains):
        env = dict(zip(known_facts, combo))
        # Respect spec invariant: TRANSFER-only built-ins are missing unless event.type == TRANSFER
        if "event.type" in env and env["event.type"] != "TRANSFER":
            for tf in TRANSFER_ONLY_BUILTINS:
                if tf in env and env[tf] is not MISSING and env[tf] is not None:
                    # Skip impossible world where non-transfer has transfer-only builtin
                    break
            else:
                pass
            if any(
                tf in env and env[tf] is not MISSING and env[tf] is not None
                for tf in TRANSFER_ONLY_BUILTINS
            ):
                continue
        e_res = eval_condition(exp_when, env)
        a_res = eval_condition(act_when, env)
        if e_res != a_res:
            return False, f"truth mismatch on env={env}: expected={e_res}, actual={a_res}"

    return True, "ok"


def compile_single(text: str) -> Rule:
    spoken = {
        "version": "AUDIT-1",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R-AUDIT",
                "priority": 10,
                "enabled": True,
                "text": text,
            }
        ],
    }
    compiled = asyncio.run(compile_rules(RuleCompiler(), spoken))
    assert len(compiled.rules) == 1
    return compiled.rules[0]


def evaluate_all_frozen_cases() -> dict:
    """Run all frozen cases and return detailed structured metrics + failure records."""
    cases = load_frozen_cases()
    exact_pass = 0
    sem_pass = 0
    compile_errors = 0
    misclassified_supported_as_undefined: list[dict] = []
    hallucinated_known_for_undefined: list[dict] = []
    failures: list[dict] = []
    sem_equiv_non_exact: list[dict] = []

    by_category: dict[str, Counter] = defaultdict(Counter)
    by_op: dict[str, Counter] = defaultdict(Counter)
    by_family: dict[str, Counter] = defaultdict(Counter)

    for c in cases:
        cat = c["category"]
        exp = c["expected"]
        exp_when = dict_to_ast(exp["when"])
        exp_compares = _collect_compares(exp_when)
        exp_ops = {cmp.op for cmp in exp_compares} or {"<empty_group>"}
        exp_facts = collect_leaf_facts(exp_when)

        families: set[str] = set()
        for f in exp_facts:
            if f in EVENT_FIELDS:
                families.add("event_field")
            elif f in BUILTIN_FACTS:
                families.add("builtin_fact")
            elif f in FEATURES:
                families.add("feature")
            elif f == "__UNDEFINED__":
                families.add("undefined_fact")
        if not families:
            families.add("empty_group")

        by_category[cat]["total"] += 1
        for op in exp_ops:
            by_op[op]["total"] += 1
        for fam in families:
            by_family[fam]["total"] += 1

        try:
            act = compile_single(c["text"])
        except CompilationError as exc:
            compile_errors += 1
            failures.append({
                "id": c["id"],
                "category": cat,
                "text": c["text"],
                "expected": exp,
                "actual": f"CompilationError: {exc}",
                "reason": f"CompilationError: {exc}",
                "notes": c.get("notes", ""),
            })
            continue

        is_exact = (
            exact_ast_equal(exp_when, act.when)
            and exp["then"]["decision"] == act.then.decision
            and exp["then"]["reason"] == act.then.reason
            and bool(exp["then"].get("freeze", False)) == bool(act.then.freeze)
            and exp["stop"] == act.stop
        )
        is_sem, reason = semantically_equivalent(exp, act)

        if is_exact:
            exact_pass += 1
            by_category[cat]["exact"] += 1
        if is_sem:
            sem_pass += 1
            by_category[cat]["semantic"] += 1
            for op in exp_ops:
                by_op[op]["semantic"] += 1
            for fam in families:
                by_family[fam]["semantic"] += 1
            if not is_exact:
                sem_equiv_non_exact.append({
                    "id": c["id"],
                    "category": cat,
                    "text": c["text"],
                    "expected": exp,
                    "actual": {
                        "when": ast_to_dict(act.when),
                        "then": {"decision": act.then.decision, "reason": act.then.reason, "freeze": act.then.freeze},
                        "stop": act.stop,
                    },
                })
        else:
            act_facts = collect_leaf_facts(act.when)
            # Check silent misclassification of supported facts as undefined
            if "__UNDEFINED__" not in exp_facts:
                unknown_emitted = {f for f in act_facts if f not in ALL_KEYWORDS}
                if unknown_emitted:
                    misclassified_supported_as_undefined.append({
                        "id": c["id"],
                        "category": cat,
                        "text": c["text"],
                        "expected_facts": sorted(exp_facts),
                        "actual_facts": sorted(act_facts),
                        "unknown_emitted": sorted(unknown_emitted),
                    })
            else:
                known_emitted = act_facts & ALL_KEYWORDS
                if known_emitted:
                    hallucinated_known_for_undefined.append({
                        "id": c["id"],
                        "category": cat,
                        "text": c["text"],
                        "known_emitted": sorted(known_emitted),
                    })
            failures.append({
                "id": c["id"],
                "category": cat,
                "text": c["text"],
                "expected": exp,
                "actual": {
                    "when": ast_to_dict(act.when),
                    "then": {"decision": act.then.decision, "reason": act.then.reason, "freeze": act.then.freeze},
                    "stop": act.stop,
                },
                "reason": reason,
                "notes": c.get("notes", ""),
            })

    return {
        "total": len(cases),
        "exact_pass": exact_pass,
        "semantic_pass": sem_pass,
        "compile_errors": compile_errors,
        "sem_equiv_non_exact_count": len(sem_equiv_non_exact),
        "sem_equiv_non_exact": sem_equiv_non_exact,
        "misclassified_supported_as_undefined": misclassified_supported_as_undefined,
        "hallucinated_known_for_undefined": hallucinated_known_for_undefined,
        "by_category": {k: dict(v) for k, v in sorted(by_category.items())},
        "by_op": {k: dict(v) for k, v in sorted(by_op.items())},
        "by_family": {k: dict(v) for k, v in sorted(by_family.items())},
        "failures": failures,
    }


FROZEN_CASES = load_frozen_cases()


@pytest.mark.parametrize("case", FROZEN_CASES, ids=[c["id"] for c in FROZEN_CASES])
def test_independent_gold_case_semantic(case: dict) -> None:
    act = compile_single(case["text"])
    ok, reason = semantically_equivalent(case["expected"], act)
    assert ok, (
        f"[{case['id']}] ({case['category']}) {reason}\n"
        f"  text:     {case['text']}\n"
        f"  expected: {case['expected']}\n"
        f"  actual:   when={ast_to_dict(act.when)} then={act.then} stop={act.stop}"
    )
