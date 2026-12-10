# P04 handoff

Branch `fix/p04-compiler-hardening` is based on P03 audit commit `9d84ffe789512b72b6f173d0c6f35abd4110f82a`. The production compiler remains `app.translator.RuleCompiler` and is wired into `app.main.create_app()`. The P01 engine and compiler injection contract are intact.

## Verified status

- Frozen audit corpus: 249/249 exact AST, 249/249 semantic, zero compilation failures. SHA-256 remained `be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45`.
- Original suite: 74 passed and 287 passing subtests. Official Night 0 replay: 2 passed, all graded fields matched. Independent audit: 287 passed, including all 6 targeted compiler probes, 21 security cases, and 11 banking and concurrency cases.
- Fresh suite: 50 spoken cases passed plus two subprocess-isolated security regressions. Combined run with both opt-ins: 414 passed and 287 passing subtests.
- Live final run: 30-request burst p95 23.90 ms, 20 concurrent rulesets p95 63.93 ms, 1500 ms gap expired in 1504.29 ms. Zero unexpected responses or timeouts. State was consistent.
- See [P04 repair evidence](P04_REPAIR.md) for the defect map, full measurements, interpretation, and reproduction commands.

## Next verification

Check independent phrasings for historical filter scope and explicit grouping, nested lists under negation, and outcome placement with quoted literals. Check the eventual hosting target for cold start, proxy timeout, single-worker operation, and replay after completed sessions. Prefer direct organizer clarification if available for conflicting decisions, repeated reasons, and MFS cash-out device IDs. The current semantics are recorded in [SPEC](SPEC.md).

Use Python 3.11 or later, install `requirements.txt`, and run one worker and one replica.

```sh
python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```
