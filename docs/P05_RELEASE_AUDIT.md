# Night Watch — P05 Final Independent Release Verification

**Release Decision:** `CONDITIONAL GO`  
*(Ready to ship after a minimal ~10-line hotfix for 2 blind-audit compiler blockers — or immediate fallback deployment of `c716cab6c2a702dffac429b2efd5f9732e8d1f7c` once repository visibility and default branch are updated.)*

**Release Candidate Audited:** `fix/p04-compiler-hardening` @ `c716cab6c2a702dffac429b2efd5f9732e8d1f7c`  
**Audit Branch:** `test/p05-release-verification`  
**Scope Compliance:** Audit-only. Zero modifications to `app/`, zero modifications to P01–P04 tests or frozen corpora, no deployment or branch merge performed.

---

## 1. Baseline & Regression Verification

| Check | Command | Actual Result |
|---|---|---|
| Frozen P03 corpus SHA-256 | `shasum -a 256 tests/audit/frozen_gold_cases.json` | `be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45` (**EXACT MATCH**) |
| P03 frozen exact & semantic check | `evaluate_all_frozen_cases()` | **249/249 exact AST**, **249/249 semantic**, **0 compile errors** |
| Combined P01–P04 + Audit + Night 0 | `NIGHT_WATCH_AUDIT=1 NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q` (prior to adding P05 files) | **414 passed, 287 subtests passed, 0 failed, 0 skipped (2.41s)** |
| Ordinary regression run (with P05 files present) | `python -m pytest -q` | All production + P04 tests pass; audit suites gated cleanly |

---

## 2. Fresh Blind Generalization Verification (90 Unseen Rules)

Authored strictly from `Night_Watch_Problem_Statement.pdf` and `Night_Watch_Rule_Language.pdf` **before** reading P04's `app/translator.py`, `docs/P04_REPAIR.md`, or `tests/test_p04_repairs.py`.

- **Corpus path:** `tests/release_audit/frozen_p05_blind_cases.json`
- **Frozen SHA-256:** `f09fc4f7e598bbf5bce25c4d4d67ced037b55715a51284dc5dc87527aa3adaad`
- **Results file:** `tests/release_audit/p05_blind_results.json`
- **Fresh valid spoken rule count:** **90**
- **First-attempt exact AST accuracy:** **86 / 90 (95.56%)**
- **First-attempt semantic accuracy:** **86 / 90 (95.56%)**
- **Compilation failures (`CompilationError` / HTTP 422):** **0 / 90**

| Section | Total | Exact AST | Semantic | Pass Rate |
|---|---:|---:|---:|---:|
| A. Complex historical features | 24 | 22 | 22 | 91.7% |
| B. Nested logical conditions | 16 | 16 | 16 | **100.0%** |
| C. Type and value handling | 18 | 18 | 18 | **100.0%** |
| D. Semantic grounding | 16 | 15 | 15 | 93.8% |
| E. Outcome extraction | 16 | 15 | 15 | 93.8% |
| **Total** | **90** | **86** | **86** | **95.56%** |

---

## 3. Findings Classification

### Confirmed Release Blockers (2 — tiny, surgical fixes)

#### `P05-BLK-01` — `BLOCKER` — `GROUP_KEY` over-filtering silently drops valid features to `undefined.*`
- **Shortest reproducible inputs:**
  1. `A-01`: `"If the combined Taka of earlier transfers from the same account to payees the customer had never paid before in the 90 minutes before this event is 85000 Taka or more, decline it as a social engineering scam, and don't check any further rules."`
  2. Night-0-style phrasing: `"If the sum of earlier transfers of the same account to payees this customer has never paid before in the 90 minutes before this event is 50000 Taka or more, decline it as mule activity, and don't check any further rules."`
  3. Possessive phrasing: `"If this customer's account has made 3 or more earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this event, hold it for the analysts as mule activity, and keep checking the rest."`
  4. `E-03`: `"Decline it as card testing. Freeze the account. Don't check any further rules. This applies when the same card has 5 or more earlier card payments in the 5 minutes before this event."`
- **Expected AST:** `f.out_new_sum_90m`, `f.out_new_sum_90m`, `f.out_count_10m`, `f.card_cnt_5m`.
- **Actual AST:** `undefined.sum_transfer_newpayee_90m`, `undefined.sum_transfer_newpayee_90m`, `undefined.count_bill_pay_card_txn_mfs_cashout_transfer_all_10m`, `undefined.count_card_txn_all_5m`.
- **Root cause:** `app/translator.py:813-816,897` (introduced in P04):
  - `GROUP_KEY` matches `this <ANY_WORD>` (`[a-z][\w-]*`), capturing `"this applies"`, `"this time"`, `"this customer's"` as explicit grouping keys.
  - `GROUP_KEY` line 815 matches `customer (?=has|had|...)` inside the new-payee filter clause (`"payees the customer had never paid before"`), producing `keys = {"account", "customer"}`.
  - Line 897 then requires `not keys or keys == {s.key}`, silently discarding the valid feature whenever any extra word matched `GROUP_KEY`.
- **Recommended minimal fix (~5 lines):**
  1. Restrict the catch-all `|[a-z][\w-]*` in `GROUP_KEY` to `same|per|grouped by` only (never `this|current`, which should only match `GROUP_ENTITY` and exclude possessive `this customer's (?:account|card|device)`).
  2. Do not extract `customer` from a new-payee relative clause (`customer (?:has|had) (?:never|not)`).
  3. Strip leading `"this applies when"` / `"this happens when"` in `INTRO`.

#### `P05-BLK-02` — `BLOCKER` — Undefined monetary facts with `"Taka"` suffix hallucinate `event.amount`
- **Shortest reproducible inputs:**
  1. `D-10`: `"If the account's daily limit is less than 50000 Taka, hold it for the analysts as mule activity, and keep checking the rest."`
  2. `"If the customer's credit limit is 100000 Taka or more, approve it with no fraud reason, and keep checking the rest."`
- **Expected AST:** Non-keyword undefined fact (evaluates as missing per Rule Language §1.6 item 5).
- **Actual AST:** `Compare("event.amount", "lt", 50000)` / `Compare("event.amount", "gte", 100000)` (wrongly matches live transactions!).
- **Root cause:** `REL_PRE`/`REL_POST` leave the trailing `"taka"` unit word inside `description` (`"the account's daily limit is taka"`), and `LATE_RULES` (`app/translator.py:970`) matches bare `\btaka\b` as `event.amount`.
- **Recommended minimal fix (~2 lines):** Consume optional trailing `taka` in `REL_PRE`/`REL_POST` (or remove bare `\btaka\b` from `LATE_RULES["event.amount"]` / restrict `event.amount` to phrases without unknown attribute nouns like `limit|cap|fee|volume|quota|salary|income|budget`).

### Non-Blocking Findings (1)

#### `P05-NB-01` — `NON-BLOCKER` — `"worth at least 10000 Taka"` triggers `sum` instead of `count` (`A-05`)
- **Input (`A-05`):** `"If the same device made no more than 2 earlier transfers or MFS cash-outs worth at least 10000 Taka in the 60 minutes before this event, approve it with no fraud reason, and keep checking the rest."`
- **Expected:** `Compare("f.dev_big_60m", "lte", 2)`.
- **Actual:** `Compare("undefined.sum_mfs_cashout_transfer_big_60m", "lte", 2)`.
- **Root cause:** `app/translator.py:873` includes `\bworth\b` in the `sum` regex even when `filt in {"big", "small"}`.
- **Minimal fix (1 line):** Exclude `\bworth\b` from `sum` detection when `filt in {"big", "small"}` (or when `worth` immediately precedes a filter comparator).

### Specification Ambiguities (Unchanged — Do Not Speculatively Alter)
- **Conflicting decisions across multiple matched rules** (genuinely silent in official PDFs; P01 keeps first-match).
- **Repeated reason codes and `NONE` alongside fraud reasons** (genuinely silent in official PDFs; P01 retains in evaluation order).
- **`MFS_CASHOUT` `device_id` vs `f.dev_big_60m`** (cross-document discrepancy; P04 aligned `docs/SPEC.md` with `app/validation.py` schema projection).

---

## 4. End-to-End Differential Testing (3 Synthetic Nights, Real Production Compiler)

Executed via `.venv/bin/python -m pytest -v tests/release_audit/test_p05_e2e_nights.py` (**3/3 PASSED**):
- **Night 1:** `SESSION_START` with spoken exact-Taka rule (`1234 Taka` → `DECLINE`), out-of-order `RULES_UPDATE` (`seq=3`) + `TRANSFER` (`seq=4`), new rule reading `f.out_count_15m` (`1`) and `f.tr_max_60m` (`1234`) from the earlier **declined** transfer, and post-update duplicate of `seq=2` replaying the exact original `DECLINE`. All graded fields matched.
- **Night 2:** Spoken negated usual-city rule (`wasn't made from the customer's usual city` → `HOLD`) + confirmed-fraud rule (`DECLINE` + `FREEZE`), concurrent withdrawals, hourly hold capacity exhaustion (`HOLD_CAPACITY_EXCEEDED` → `APPROVE` preserving `matched_rules`) and next-hour Dhaka clock reset, `INTERNAL` transfer held then captured by `LEGIT` verdict, and `FRAUD` verdict releasing hold + propagating `counterparty.confirmed_fraud = True`. All graded fields matched.
- **Night 3 (+ concurrent Night 4):** Missing `seq=2`, gap expiry, late `409 STALE_SEQ`, and strict cross-session isolation across two concurrent nights sharing identical `account_id` (`A-501`) and `customer_id` (`C-501`), including freeze isolation. All graded fields matched.

---

## 5. Final Security & Compliance Verification

Executed via `.venv/bin/python -m pytest -v tests/release_audit/test_p05_security_preflight.py` (**9/9 PASSED**):
- **Subprocess-isolated bounded ReDoS verification (3s timeout per child process; robustness-only):**
  - `outro_and_25` (207 chars): **3.963 ms** *(was >30,000 ms in P03)*
  - `outro_and_3500` (14,107 chars): **14.272 ms**
  - `outro_and_then_500` (5,107 chars): **7.859 ms**
  - `parens_4000` (8,105 chars): **11.463 ms**
  - `quotes_1500` (12,522 chars): **12.237 ms**
  - `not_600` (14,505 chars): **16.074 ms**
  - Exponential behavior is **completely eliminated**.
- **Spec-valid security & API compliance:** Quoted prompt-injection instructions stay inert; malformed JSON returns `400 {"error":"MALFORMED_JSON"}`; static scan confirms zero `eval`/`exec`/`__import__`/external HTTP/LLM SDK calls in `app/`, zero secrets/API keys in tracked files, and zero official competition PDFs or `Night_Watch_Night_0.json` committed to git.

---

## 6. Deployment Preflight

- **Environment:** Python `3.12.6` (>= 3.11), `pip check` clean (`No broken requirements found`).
- **Runtime dependencies (`requirements.txt`):** `fastapi==0.141.1`, `uvicorn==0.52.1` only. Zero model downloads, zero external runtime credentials/APIs.
- **Clean-process HTTP smoke test** (`tests/release_audit/preflight_smoke.py`) using exact launch command:
  ```sh
  python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
  ```
  - Bound to `0.0.0.0`, dynamic `PORT=55479`, 1 worker.
  - Startup to `GET /health` `200 {"status":"ok"}`: **407.72 ms** (well under 90s readiness limit).
  - `POST /decide` `SESSION_START` (real `RuleCompiler`): `200 ACK` in **12.85 ms**.
  - `POST /decide` `TRANSFER` (real rule evaluation): `200 DECLINE` (`ACCOUNT_TAKEOVER`, `FREEZE`, `txn.geo_is_home: false`) in **6.16 ms**.

---

## 7. Repository Release Requirements (Verified Read-Only via `gh repo view`)

1. **Repository visibility is currently `PRIVATE`** (`isPrivate: true`, `https://github.com/A-K-M-Asifuzzaman/RUET_HAC`).
   - *Required before 10 PM BST submission:* Set repository visibility to **Public** OR add the organizer GitHub account as a collaborator (per Problem Statement §13).
2. **Default branch is currently `feat/p01-deterministic-engine`** (points to `923f854`, which has `UnavailableCompiler` and returns HTTP 422 on spoken rules!).
   - *Required before 10 PM BST submission:* Merge the final approved release commit into `main` (or update the default branch to the final release branch) and verify the deployed service runs that exact commit with `--workers 1` and 1 replica.

---

## 8. Recommended Production Commit

- **Preferred (if ~10 min available before deployment):** Apply a surgical ~10-line hotfix on top of `c716cab6c2a702dffac429b2efd5f9732e8d1f7c` fixing `P05-BLK-01`, `P05-BLK-02`, and `P05-NB-01`, confirm **90/90** on `tests/release_audit/test_p05_blind_generalization.py` plus **414/414** on P01–P04, and deploy that hotfix commit.
- **Immediate fallback (if deploying right now):** `c716cab6c2a702dffac429b2efd5f9732e8d1f7c` (`fix/p04-compiler-hardening`), after resolving the two repository settings above.
