# P05.1 release hotfix

Base commit `fcf5b7f086fa4692f829dad92cd955e394fbd592`, on branch `fix/p051-release-hotfix`. The P05 baseline reproduced all four published frozen failures before changes. [P05 audit](P05_RELEASE_AUDIT.md)

| Finding | Repair |
| --- | --- |
| P05-BLK-01 | Limit unknown grouping keys to explicit grouping constructions, anchor sentence subjects and strip outcome-led introductions. |
| P05-BLK-02 | Remove threshold currency units from grounding and require an explicit transaction-amount description. |
| P05-NB-01 | Keep historical counts as counts when “worth” introduces a supported per-event amount filter. |

## Verification

| Check | Result |
| --- | --- |
| P03 frozen | 249/249 exact AST and semantic, zero compile errors |
| P05 frozen | Improved from 86/90 to 90/90 exact AST and semantic, zero compile errors |
| Combined regression on Python 3.11.14 and 3.12.6 | 531 passed and 287 subtests passed on each, zero failures and skips |
| Fresh targeted examples | 15 passed, including unsupported-group and unknown-monetary counterexamples |
| Official Night 0 | All graded fields matched |
| Synthetic nights | 3/3 |
| P05 and original security suites | 9/9 and 21/21 |
| Clean-process HTTP preflight | One worker with dynamic `PORT`. Health 200 in 282.19 ms from launch, session start 200 in 11.53 ms, transfer 200 in 4.24 ms with the expected decline, freeze, and fact. |

Both corpus SHA-256 values matched before and after the hotfix.

- P03 `be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45`
- P05 `f09fc4f7e598bbf5bce25c4d4d67ced037b55715a51284dc5dc87527aa3adaad`

```sh
python -m pytest -q tests/release_audit/test_p05_blind_generalization.py
NIGHT_WATCH_AUDIT=1 NIGHT_WATCH_RELEASE_AUDIT=1 NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q
python tests/release_audit/preflight_smoke.py
```

## Release prerequisites

Use the exact pushed hotfix commit, the pinned FastAPI and Uvicorn requirements, and the single-worker command in the README. `pip check` passed. Native Python launch is verified. Docker is optional for this release and has no build verification. Confirm organizer access to the private repository and verify the public HTTPS endpoint after authorized deployment. Conflicting decisions, repeated reasons, and the MFS cash-out device discrepancy retain the [documented behavior](SPEC.md).
