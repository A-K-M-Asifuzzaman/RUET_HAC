"""P05 fresh blind generalization verification against frozen 90-case corpus."""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import pytest

from app.compiler import CompilationError
from tests.audit.test_independent_compiler import (
    ast_to_dict,
    compile_single,
    dict_to_ast,
    exact_ast_equal,
    semantically_equivalent,
)

FROZEN_P05_PATH = Path(__file__).parent / "frozen_p05_blind_cases.json"
FROZEN_P05_SHA256 = "f09fc4f7e598bbf5bce25c4d4d67ced037b55715a51284dc5dc87527aa3adaad"


def load_p05_cases() -> list[dict]:
    raw = FROZEN_P05_PATH.read_text(encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert digest == FROZEN_P05_SHA256, f"Frozen P05 corpus mutated: {digest} != {FROZEN_P05_SHA256}"
    return json.loads(raw)["cases"]


def evaluate_p05_blind_corpus() -> dict:
    cases = load_p05_cases()
    exact_pass = 0
    sem_pass = 0
    compile_errors = 0
    sem_equiv_non_exact: list[dict] = []
    failures: list[dict] = []
    by_section: dict[str, Counter] = defaultdict(Counter)

    for c in cases:
        sec = c["section"]
        exp = c["expected"]
        exp_when = dict_to_ast(exp["when"])
        by_section[sec]["total"] += 1
        try:
            act = compile_single(c["text"])
        except CompilationError as exc:
            compile_errors += 1
            failures.append({
                "id": c["id"],
                "section": sec,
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
        actual_dict = {
            "when": ast_to_dict(act.when),
            "then": {"decision": act.then.decision, "reason": act.then.reason, "freeze": act.then.freeze},
            "stop": act.stop,
        }
        if is_exact:
            exact_pass += 1
            by_section[sec]["exact"] += 1
        if is_sem:
            sem_pass += 1
            by_section[sec]["semantic"] += 1
            if not is_exact:
                sem_equiv_non_exact.append({
                    "id": c["id"],
                    "section": sec,
                    "text": c["text"],
                    "expected": exp,
                    "actual": actual_dict,
                })
        else:
            failures.append({
                "id": c["id"],
                "section": sec,
                "text": c["text"],
                "expected": exp,
                "actual": actual_dict,
                "reason": reason,
                "notes": c.get("notes", ""),
            })

    return {
        "frozen_p05_sha256": FROZEN_P05_SHA256,
        "total": len(cases),
        "exact_pass": exact_pass,
        "semantic_pass": sem_pass,
        "compile_errors": compile_errors,
        "sem_equiv_non_exact_count": len(sem_equiv_non_exact),
        "sem_equiv_non_exact": sem_equiv_non_exact,
        "by_section": {k: dict(v) for k, v in sorted(by_section.items())},
        "failures": failures,
    }


P05_CASES = load_p05_cases()


@pytest.mark.parametrize("case", P05_CASES, ids=[c["id"] for c in P05_CASES])
def test_p05_blind_case_semantic(case: dict) -> None:
    act = compile_single(case["text"])
    ok, reason = semantically_equivalent(case["expected"], act)
    assert ok, (
        f"[{case['id']}] ({case['section']}) {reason}\n"
        f"  text:     {case['text']}\n"
        f"  expected: {case['expected']}\n"
        f"  actual:   when={ast_to_dict(act.when)} then={act.then} stop={act.stop}"
    )
