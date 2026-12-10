# Night Watch P04 repair evidence

P03 base `9d84ffe789512b72b6f173d0c6f35abd4110f82a`. P02 compiler baseline `f7fc70772d494956cad66f2202efd9cbc1737594`. The local official documents matched the P01 source extracts. The workspace contained the Problem Statement, Rule Language and Night 0, with no Participant Guidelines file.

## Defect map

| Audit ID | Repair | Verification |
| --- | --- | --- |
| NW-AUD-01 | Recognize negation and away/different-from wording in home-location predicates | BI-03, LG-11, LG-15, MP-03 and fresh city/district predicates |
| NW-AUD-02 | Parse numeric units outside quotes and preserve operator and literal types | NP-04, NP-10, NP-11, probes D/F, mixed-type and unit-bearing fresh cases |
| NW-AUD-03 | Parse article-bearing event lists and paired event alternatives | EV-01, EV-11 and fresh alternatives across event types |
| NW-AUD-04 | Extract exact historical counts from guarded cardinal phrases | NP-01, fresh bill/card/outgoing/login counts and a count with a separate amount filter |
| NW-AUD-05 | Resolve history aggregation before individual first-seen date grounding | FT-39, SG-30, MP-13 and fresh missing-date versus present-date filters |
| NW-AUD-06 | Require compatible aggregation, event mix, filter, field, window, inclusion and explicit group key | SG-07, probes B/E and fresh wrong-window, wrong-key, wrong-filter and wrong-inclusion cases |
| NW-AUD-07 | Separate usual location, event location and the home-location predicate | EF-10, BI-04 and fresh district value/missing cases |
| NW-AUD-08 | Recognize bare customer identity as a customer ID | EF-04 and fresh IDs with opaque values |
| NW-AUD-09 | Restrict entity ID matches to phrases identifying the entity or its ID | SG-18, probe A and fresh unsupported account, merchant and payee attributes |
| NW-AUD-10 | Recognize first-seen spelling variants and preserve literal values | OP-19, probe C and fresh quoted date, null, and missing checks |
| NW-AUD-11 | Give each paired group its own operands and leave outer list separators to the enclosing parser | LG-12, LG-02 and fresh nested negation with mixed leaf families |
| NW-AUD-12 | Scan trailing connectors, quoted spans and parentheses without the old repeated-backtracking and repeated-copy paths | Unchanged security audit, isolated child-process regressions and scaling measurements below |
| NW-AUD-13 | Ground the historical device-change result separately from current event device fields | MP-19 and fresh device-change and current-device cases |
| NW-AUD-14 | Ground minutes since a SIM swap for missing and numeric comparisons | OP-17 and fresh measured-in-minutes wording |
| NW-AUD-15 | Document that HTTP schema projection removes extra cash-out device IDs | SPEC checked against the unchanged validation and feature code |
| NW-AUD-16 | Keep synchronous compilation after remeasuring the bounded local parser | Existing cold compilation benchmark and isolated parser timing below |

The baseline compiler and targeted test command reproduced 27 failures before changes. P03 independently recorded an additional failure in the suffix security regression. P04 reused that unchanged security test against the patched implementation. Intermediate tests caught an overly strict interpretation of a possessive customer reference in a latest-memo description. The final feature checks distinguish ordinary possessives from an explicit grouping key.

## Before and after

| Check | P03 baseline | P04 |
| --- | ---: | ---: |
| Frozen exact AST | 227/249 | 249/249 |
| Frozen automated semantic | 228/249 | 249/249 |
| Frozen compilation failures | 7 | 0 |
| Targeted compiler probes | 0/6 | 6/6 |
| Security audit | 20/21 | 21/21 |
| Banking and concurrency audit | 11/11 | 11/11 |
| All P03 audit tests | 259 passed, 28 failed | 287 passed, 0 failed |
| Official Night 0 replay | Passed | Passed all graded fields |

P03's automated semantic count included one tautology-masked grounding error, OP-19. P04 matches the expected first-seen field in that case and has no semantic-only matches in the frozen set. The frozen corpus and P03's recorded results were preserved. The SHA-256 before and after was `be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45`. These are local verification metrics. The frozen corpus was visible during repair, so its result is regression evidence.

The original suite had 74 passes, one environment-gated Night 0 skip and 287 passing subtests. P04's separate suite adds 50 newly authored examples and two child-process tests of existing security probes with a six-second process timeout. Expected ASTs were written directly from the rule language.

## Reliability

Final local run of `python tests/audit/bench_live_server.py` against one Uvicorn worker.

| Scenario | Count | p50 ms | p95 ms | Max ms |
| --- | ---: | ---: | ---: | ---: |
| Out-of-order burst in one session | 30 | 18.83 | 23.90 | 24.06 |
| Six independent sessions with updates | 36 | 45.12 | 91.26 | 101.92 |
| Cold compilation of 100 rules across 20 concurrent rulesets | 20 | 43.00 | 63.93 | 63.93 |
| 1500 ms gap expiry | 1 | 1504.29 | 1504.29 | 1504.29 |

Health returned HTTP 200 in 14.59 ms. The delayed skipped event returned the expected 409 in 3.71 ms. All account state checks passed, with zero timeouts or unexpected status codes. Concurrent-session latency varied between two local runs.

The existing suffix regression took 0.263 ms at most over five cold runs. Across six unchanged pathological parser fixtures, the worst sampled cold run was 23.610 ms. Before the additional linear parenthesis scan, the existing nested-parentheses fixture took 149.363 ms in one P04 measurement. The final maximum for that fixture was 15.714 ms across five runs. Independent scaling with punctuation suffixes gave medians of 0.0029, 0.0129, 0.0905 and 0.3807 ms at 38, 150, 1046 and 4118 characters respectively. These samples support keeping local synchronous compilation for the measured workload. The existing per-text length guard remains in place.

The in-process retention check completed 500 sessions and 1500 deliveries. Ten sampled post-end duplicates all replayed the correct balance. Traced Python allocation grew by 6.72 MiB after collection, with a 6.99 MiB peak over baseline. The measurement covers a short run and excludes native process memory. Completed sessions remain available for replay.

## Verify and launch

```sh
python -m pytest -q --ignore=tests/audit --ignore=tests/test_p04_repairs.py
python -m pytest -q tests/audit
python -m pytest -q tests/audit/test_targeted_probes.py tests/audit/test_security_audit.py tests/audit/test_backend_audit.py
NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q tests/test_night0.py
python -m pytest -q tests/test_p04_repairs.py
NIGHT_WATCH_AUDIT=1 NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q
shasum -a 256 tests/audit/frozen_gold_cases.json
```

Python 3.11 with the pinned direct dependencies passed `pip check`. The installed runtime distribution files occupy about 15 MiB on the local macOS Python 3.11 environment, excluding Python itself. The app needs no service credentials or model downloads. Install `requirements.txt` and use one process and one replica with the host's `PORT`.

```sh
python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```

## Remaining limitations

The compiler uses deterministic language patterns. Independently authored paraphrases, wider combinations of history filters, counted groups under negation, and clauses split around outcomes remain good verification targets. The official rules are silent on conflicting decisions and repeated reasons. The documents disagree about device IDs on MFS cash-outs. P04 retains the documented P01 behavior for all three. A deployment still needs a hosted cold-start, HTTPS, proxy-timeout, and uptime check.
