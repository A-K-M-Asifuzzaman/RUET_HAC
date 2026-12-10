# P02 handoff

The production spoken-rule compiler is `app/translator.py:RuleCompiler`, the default in `app.main.create_app()`. P01 interfaces are unchanged. `Compiler` injection still works for deterministic tests, and `UnavailableCompiler` remains for reference only.

## Status

- Night 0 passes all graded fields both through ASGI (`NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q tests/test_night0.py`) and against a live single-worker Uvicorn over TCP.
- The three Night 0 texts compile to exactly the authoritative AST of Rule Language §1.7.
- The full suite has 74 passed, 1 skipped, and 287 subtests. That includes 124 gold conditions in 2 outcome templates, 55 held-out paraphrases (round 1 first run 34/35, round 2 first run 20/20), and production HTTP tests.
- Compilation is deterministic and local, with sub-millisecond median per rule and a 53 ms worst case on adversarial 20,000-character input. There are no external calls or credentials, and no LLM fallback.

## P01 changes

Only `app/main.py` changed: the default compiler is now `RuleCompiler`. No P01 defect was found. Conflicting-decision and repeated-reason policies are untouched.

## Suggested independent verification

1. Write paraphrases of every keyword in other wording and compare the ASTs with `translate()`.
2. Probe `in`/`not_in` lists of enum words, nested `not` over counted lists, and outcome-in-the-middle sentences.
3. Feed texts where a feature description contains comparison-like constants, such as `dev_big_60m` and `small_card_10m`.
4. Run a multi-night load test through Uvicorn with bursts of 30 concurrent compilations.

See the README sections on the compiler, evidence, and limitations.
