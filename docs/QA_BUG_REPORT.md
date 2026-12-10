# Night Watch QA Bug Report & Reproduction Guide

**Tested Commit:** `9841238` (`feat/p01-deterministic-engine`)  
**Suite Used:** Independent 23-test live HTTP QA suite + Official Keyword Table (`Night_Watch_Rule_Language.pdf` §2) probe  
**Overall Live HTTP Result:** `18 passed, 5 failed` (plus 3 Keyword Table wording failures)

> **What is solid:** `/health`, Night 0 official replay, all 15 event types, `400` validation & `seq` preservation, `409` (`STALE_SEQ`, `PAYLOAD_MISMATCH`), `422` semantics, pipeline precedence (`SALARY` > `ACCOUNT_FROZEN` > `INSUFFICIENT_FUNDS`), `INTERNAL` transfers, `hold_capacity_per_hour` + Dhaka hour reset, `ANALYST_VERDICT` (`FRAUD`/`LEGIT` & `confirmed_fraud`), 8 built-in facts, OOO across `RULES_UPDATE`/`ANALYST_VERDICT`/`SESSION_END`, `1500ms` gap timeout/rescue, multi-gap `<8s` SLA, idempotency, 30-request Rush Hour concurrency, and cross-session isolation all **PASSED**.

---

## Confirmed Bugs to Fix (5 Compiler Bugs + 1 Rule-Aggregation Risk)

### BUG-1 (Regression in PR #3): `(and this one)` breaks `f.agents_90m` and `f.card_max_120m`
- **Severity:** High (was passing before `fix/p04-compiler-hardening`, regressed)
- **Where:** `app/translator.py` (`protect()` / `INCLUDE` / `feature()`)
- **Symptom:**
  - `"the number of different MFS agents among earlier MFS cash-outs (and this one) of the same account in the 90 minutes before this event"` compiles to `undefined.distinct_mfs_cashout_all_90m` instead of `f.agents_90m`.
  - `"the largest amount among earlier card payments (and this one) of the same card in the 120 minutes before this event"` compiles to `undefined.max_card_txn_all_120m` instead of `f.card_max_120m`.
- **Expected:** `f.agents_90m` and `f.card_max_120m` (`include_current=True`).
- **Repro Tests:** `test_qa_01_and_this_one_self_inclusive_features` (also `test_bh07`, `test_12` in external QA suite).

---

### BUG-2: `"account's age in days"` miscompiles to `event.customer.age_band`
- **Severity:** High (silently evaluates to `False` instead of `422`!)
- **Where:** `app/translator.py` (`LATE_RULES` lines ~851–856)
- **Symptom:** `"the account's age in days is more than -5"` fails to match `event.customer.account_age_days` (`account age|account_age|days old|age of (?:the|their) account|opened`) and falls through to `event.customer.age_band` (`\bage\b`), compiling to `event.customer.age_band > -5` (always `False` because `age_band` is a string!).
- **Expected:** `event.customer.account_age_days`.
- **Suggested Fix:** Add `account(?:'s)? age(?: in days)?` to `event.customer.account_age_days` before `event.customer.age_band`.
- **Repro Test:** `test_qa_02_account_age_in_days`.

---

### BUG-3: Official wording `"last activity before tonight"` becomes `undefined`
- **Severity:** High (breaks `DORMANT_REACTIVATION` rules using official Keyword Table wording)
- **Where:** `app/translator.py` (`LATE_RULES` line ~852)
- **Official Spec (`Rule Language` p.10 & `Problem Statement` p.9):**  
  `event.customer.last_active_days` = *"Days since the customer's last activity before tonight."*
- **Symptom:** `"days since the customer's last activity before tonight is 90 or more"` compiles to `undefined.days_since_the_customer_s_last_activity_before_tonight_is` (always missing/`False`).
- **Expected:** `event.customer.last_active_days`.
- **Suggested Fix:** Add `last activity` to the `event.customer.last_active_days` regex.
- **Repro Test:** `test_qa_03_last_activity_before_tonight`.

---

### BUG-4: Official wording `"the customer's usual city or district"` fails with `422 COMPILATION_FAILED`
- **Severity:** High (causes `422` on `SESSION_START` / `RULES_UPDATE`)
- **Where:** `app/translator.py` (`Parser.parse_leaf` splitting on `"or"`)
- **Official Spec (`Rule Language` p.10):**  
  `event.customer.home_geo` = *"The customer's usual city or district."*
- **Symptom:** `"the customer's usual city or district is \"Dhaka\""` splits on `"or"` inside `parse_leaf`, leaving `"the customer's usual city"` with no comparison and raising `CompilationError: No comparison in "the customer's usual city"`.
- **Expected:** Compiles cleanly to `event.customer.home_geo == "Dhaka"`.
- **Suggested Fix:** Protect `"city or district"` (and `"city/district"`) in `protect()` before `Parser` tokenizes `"or"`.
- **Repro Test:** `test_qa_04_usual_city_or_district`.

---

### BUG-5: `event.beneficiary.bank` and `event.beneficiary.name` miscompile to `event.counterparty.*`
- **Severity:** High (reads wrong field, always missing on `BENEFICIARY_ADD`)
- **Where:** `app/translator.py` (`LATE_RULES` lines ~859–864)
- **Official Spec (`Rule Language` p.10):**
  - `event.beneficiary.bank`: *"The saved payee's bank (beneficiary add)."*
  - `event.beneficiary.name`: *"The saved payee's name (beneficiary add)."*
- **Symptom:** Because `event.counterparty.bank` / `event.counterparty.name` appear **before** `event.beneficiary.bank` / `event.beneficiary.name` in `LATE_RULES` and `PAYEE` matches `"payee"`, `"the saved payee's bank"` compiles to `event.counterparty.bank` and `"the saved payee's name"` compiles to `event.counterparty.name`.
- **Expected:** `event.beneficiary.bank` and `event.beneficiary.name` when `"saved"` or `"beneficiary"` is present.
- **Suggested Fix:** Move `event.beneficiary.*` rules **above** `event.counterparty.*` in `LATE_RULES` (or require `saved` / `beneficiary` to route to `beneficiary.*`).
- **Repro Test:** `test_qa_05_beneficiary_bank_and_name`.

---

### RISK-6 (Design / Multi-Rule Aggregation): `aggregate()` uses `matches_[0]` instead of severity precedence
- **Severity:** Medium–High (Spec ambiguity, but risky in production)
- **Where:** `app/rules.py` (`aggregate()`, lines 93–101)
- **Symptom:**
  1. When Rule 1 (`priority=10`, `HOLD`, `stop=false`) and Rule 2 (`priority=10`, `DECLINE`, `freeze=true`, `stop=false`) both match, `aggregate()` returns `decision="HOLD"` and `ledger.py` does NOT freeze (`actions=[]`) because `decision != "DECLINE"`.
  2. Similarly, if Rule 1 (`APPROVE`, `stop=false`) matches before a `DECLINE` rule, `aggregate()` returns `APPROVE`.
  3. When `HOLD (SOCIAL_ENGINEERING_SCAM)` and `APPROVE (NONE)` both match (`stop=false`), `reason_codes` returns `["SOCIAL_ENGINEERING_SCAM", "NONE"]`.
- **Why it matters:** `Problem Statement §10.2 Step 6` states: *"The final decision is DECLINE and any matched DECLINE rule has 'freeze': true"*, which strongly implies `DECLINE > HOLD > APPROVE` severity precedence when multiple rules match. Also `§8.2` says `["NONE"] when there is nothing to report`.
- **Repro Test:** `test_qa_06_multi_rule_severity_precedence_and_none_reason` (marked with clear assertion showing current vs recommended behavior).

---

## How to Verify Fixes Locally

```sh
# 1. Run the standalone repro suite on this branch:
python -m pytest -v tests/test_qa_repro.py

# 2. Run the full existing test suite:
python -m pytest -q
```
