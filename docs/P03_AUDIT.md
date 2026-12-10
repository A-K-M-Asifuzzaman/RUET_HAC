# Night Watch — P03 Independent Adversarial Verification Report

**Verdict:** `FAIL` (blocking P1 compiler semantic and HTTP 422 defects confirmed; P01 deterministic banking/session/feature engine verified `PASS`)  
**Audited Baseline:** `feat/p02-rule-compiler` @ `f7fc70772d494956cad66f2202efd9cbc1737594`  
**Audit Branch:** `test/p03-independent-audit`  
**Authoritative Sources:** `Night_Watch_Problem_Statement.pdf` (17 pp.), `Night_Watch_Rule_Language.pdf` (16 pp.), `Night_Watch_Night_0.json` (no local Participant Guidelines file present).  
**Scope Compliance:** Zero edits under `app/`; zero edits to existing P01/P02 tests; all audit suites run locally against our own service.

---

## 1. Executive Summary

| Verification Track | Result | Quantitative Evidence |
|---|---|---|
| Existing baseline suite (`python -m pytest -q`) | **PASS** | 74 passed, 288 skipped (audit + Night 0), 287 subtests passed (1.02s) |
| Official Night 0 replay (`NIGHT_WATCH_REPLAY_NIGHT0=1`) | **PASS** | 2 passed (0.21s) |
| Independent frozen compiler gold suite (249 fresh cases) | **FAIL** | **228/249 (91.57%)** first-run semantic; **227/249 (91.16%)** exact AST; **7 `CompilationError` (HTTP 422)**; **4** supported facts silently misclassified as undefined; **2** undefined facts hallucinated as registered keywords; **1** tautology-masked grounding bug (`OP-19`) |
| Post-inspection targeted compiler probes (6 probes) | **FAIL** | 0/6 passed — confirmed 6 additional defect manifestations (`PROBE-A`..`PROBE-F`) |
| Prompt injection & untrusted data (9 spec-valid tests) | **PASS** | 9/9 passed — quoted instructions, competing outcomes/freeze/stop, Bangla/Unicode, empty strings, and `⟦...⟧` inside quotes stay inert |
| Security & robustness boundary (12 tests) | **FAIL** | 11/12 passed; **1 confirmed $O(2^N)$ ReDoS** in `OUTRO` (`app/translator.py:140`) stalling **6.08s** on 107 chars (`and * 22`) and **>12s** (>8s HTTP timeout) on 111 chars |
| Deterministic backend audit (Ledger, Session, Facts) | **PASS** | 11/11 comprehensive tests passed (0.50s) |
| Live single-worker Uvicorn concurrency & latency | **PASS** | 0 timeouts, 0 unexpected status codes, 100% state consistent; 30-burst max **32.68 ms**; 20 concurrent rulesets (100 cold rules) max **91.54 ms**; 1500 ms gap expiry **1506.54 ms** |

**Defect Counts:** **0 P0**, **11 P1**, **4 P2**, **1 P3** (16 total distinct defects).

---

## 2. Independent Frozen Compiler Suite Protocol & Results

Strict independence was preserved: `tests/audit/build_frozen_gold_suite.py` and `tests/audit/frozen_gold_cases.json` were authored solely from `Night_Watch_Problem_Statement.pdf`, `Night_Watch_Rule_Language.pdf`, and `app/models.py` **before** reading `app/compiler.py`, `app/translator.py`, `docs/SPEC.md`, `docs/STATE.md`, or any existing compiler test.

- **Frozen suite path:** `tests/audit/frozen_gold_cases.json`
- **Frozen SHA-256:** `be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45` (verified at runtime by `tests/audit/test_independent_compiler.py`)
- **Valid spoken rule count:** **249** fresh cases (target >= 150)
- **Registered keyword coverage:** **93 / 93** (36/36 event fields, 8/8 built-in facts, 49/49 features)
- **Operator coverage:** **10 / 10** (`eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains_any`, `is_missing`) + empty `all`/`any` groups
- **First-run semantic accuracy:** **228 / 249 (91.57%)** *(note: `OP-19` passed truth-table equivalence only because both `event.counterparty.first_seen == null` and `event.counterparty.account_id == null` are tautologically `False` under Rule Language §1.4; excluding that masked grounding bug gives **227 / 249 = 91.16%**)*
- **First-run exact AST accuracy:** **227 / 249 (91.16%)**
- **Machine-readable output:** `tests/audit/audit_results.json`

### Coverage by Fact Family (Frozen 249-Case Baseline)

| Fact Family | Total Cases | Semantic Pass | Pass Rate |
|---|---:|---:|---:|
| `event_field` | 125 | 113 | 90.4% |
| `builtin_fact` | 32 | 26 | 81.2% |
| `feature` | 97 | 89 | 91.8% |
| `undefined_fact` | 19 | 17 | 89.5% |
| `empty_group` | 2 | 2 | 100.0% |

### Coverage by Operator (Frozen 249-Case Baseline)

| Operator | Total Cases | Semantic Pass | Pass Rate |
|---|---:|---:|---:|
| `eq` | 97 | 83 | 85.6% |
| `neq` | 4 | 3 | 75.0% |
| `gt` | 13 | 11 | 84.6% |
| `gte` | 104 | 96 | 92.3% |
| `lt` | 6 | 6 | 100.0% |
| `lte` | 37 | 34 | 91.9% |
| `in` | 11 | 10 | 90.9% |
| `not_in` | 6 | 5 | 83.3% |
| `contains_any` | 12 | 12 | 100.0% |
| `is_missing` | 7 | 6 | 85.7% |
| `<empty_group>` | 2 | 2 | 100.0% |

### Confirmed Supported Facts Silently Misclassified as Undefined

| Case ID | Supported Fact | Emitted Undefined Fact | Rule Text Excerpt |
|---|---|---|---|
| `EF-04` | `event.customer.id` | `undefined.the_customer` | `if the customer is "C-409"` |
| `FT-39` | `f.out_new_sum_90m` | `undefined.sum_transfer_all_90m` | `total amount of earlier transfers of the same account to payees with no first-seen date in the 90 minutes before this event` |
| `MP-13` | `f.out_new_sum_90m` | `undefined.sum_transfer_all_90m` | Same phrasing inside 3-clause `all` rule |
| `OP-17` | `f.mins_since_sim_swap` | `undefined.the_customer_s_latest_sim_swap_time_in_minutes` | `the customer's latest SIM swap time in minutes is missing or null` |

### Confirmed Undefined Facts Hallucinated as Registered Keywords

| Case / Probe | Expected | Hallucinated Keyword | Rule Text Excerpt |
|---|---|---|---|
| `SG-07` | Undefined (no inclusive 60m sum) | `f.out_sum_60m` (exclusive!) | `total amount of earlier outgoing payments (...) in the 60 minutes before this event, including this event` |
| `SG-18` | Undefined | `event.merchant.id` | `the merchant's fraud rating is more than 7` |
| `PROBE-A` | Undefined | `event.account_id` | `the customer's account risk score is more than 50` |
| `PROBE-B` | Undefined (no device-keyed MFS count) | `f.cashouts_10m` (account-keyed!) | `earlier MFS cash-outs of the same device in the 10 minutes before this event` |
| `PROBE-E` | Undefined (no exclusive 30m payee senders) | `f.cp_senders_30m` (inclusive!) | `different sender accounts ... same payee account in the 30 minutes before this event, not counting this one` |

### Investigation of Both Known P02 Failures

1. **`"the account has made 0 bill payments in the 20 minutes before this one"` (`NP-01`)**
   - **Spec validity:** Valid under Rule Language §1.4 (`eq`), §1.7 (exact digit `0`, plain English wording of `f.bills_20m`).
   - **Status:** Still FAILS with `CompilationError: No comparison in 'the account has made 0 bill payments in the 20 minutes before this one'`.
   - **Expected AST:** `Compare("f.bills_20m", "eq", 0)`.
2. **`"the event is either a transfer or a card payment"` (`EV-01`)**
   - **Spec validity:** Valid under Rule Language §1.7 (`either ... or ...` grouping, plain event names).
   - **Status:** Still FAILS with `CompilationError: No comparison in 'the event is either a transfer or a card payment'`.
   - **Semantic equivalence note:** `AnyOf((Compare("event.type", "eq", "TRANSFER"), Compare("event.type", "eq", "CARD_TXN")))` and `Compare("event.type", "in", ["TRANSFER", "CARD_TXN"])` are **strictly semantically equivalent** on all events (both evaluate to `False` if `event.type` is missing/null, and `event.type` is never echoed in `facts`). Either compiled form is grading-equivalent.

---

## 3. Detailed Defect Registry

### NW-AUD-01 — `P1` — Inverted polarity on negated `txn.geo_is_home`
- **Official spec:** `Rule Language §1.5, §2 (p. 11)` (`txn.geo_is_home`).
- **Failing inputs:** `BI-03`, `LG-11`, `LG-15`, `MP-03` — e.g. `"If the event was not made from the customer's home city, hold it for the analysts as an account takeover, and keep checking the rest."`
- **Expected AST:** `Compare("txn.geo_is_home", "eq", False)`
- **Actual AST:** `Compare("txn.geo_is_home", "eq", True)` (completely inverted truth value!)
- **Root cause:** `app/translator.py:923-925` — `away` regex only checks `\baway\b|\boutside\b|\bnot (?:in|at|from)\b|\bother than\b|\belsewhere\b`; misses `"not made from"`, `"not made in"`, `"wasn't made from"`, `"not the customer's home"`, `"differs from"`, etc.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "BI-03 or LG-11 or LG-15 or MP-03"`
- **Scoring dimensions:** Rule engine (14), Consequences (12), Ledger (10).
- **Minimal repair:** Broaden `away` in `implicit()` (`app/translator.py:924`) to match negated phrasing (`\b(?:not|n't|never)\b` before `in|at|from|made|match|home|usual`, plus `away|outside|other than|different from|differs from|elsewhere`).

### NW-AUD-02 — `P1` — Exact `eq`/`neq` and numeric `in` lists crash (`422`) when units follow digits
- **Official spec:** `Rule Language §1.7 (p. 7)` (`Numbers: "Taka" or "minutes" may follow`, `neq: "is not equal to"`).
- **Failing inputs:** `NP-04` (`"the amount is 1 Taka"`), `NP-10` (`"the amount is equal to 25000 Taka"`), `NP-11` (`"the amount is not equal to 1000 Taka"`), `PROBE-D` (`"the customer's account age is 30 days"`), `PROBE-F` (`"the amount is one of 1000 Taka, 2000 Taka"`).
- **Expected AST:** `Compare("event.amount", "eq", 1)`, `Compare("event.amount", "eq", 25000)`, `Compare("event.amount", "neq", 1000)`, `Compare("event.customer.account_age_days", "eq", 30)`, `Compare("event.amount", "in", [1000, 2000])`.
- **Actual:** `CompilationError: No comparison in ...` (causes HTTP **422 `COMPILATION_FAILED`** on `SESSION_START`/`RULES_UPDATE`).
- **Root cause:** `app/translator.py:549` (`EQUALITY`) and `app/translator.py:265` (`VALUE_ITEM`) both attach negative lookahead `(?!\s*(?:or_|minutes?|taka|times|days?))`, rejecting any number followed by a unit word even when no relational suffix (`or_...`) is present!
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "NP-04 or NP-10 or NP-11"` and `.venv/bin/python -m pytest -q tests/audit/test_targeted_probes.py -k "probe_d or probe_f"`
- **Scoring dimensions:** Rule engine (14), Facts & features (18), Consequences (12), Ledger (10).
- **Minimal repair:** In `EQUALITY` (`app/translator.py:549`), only forbid `(?!\s*(?:[a-z%'-]+\s+){0,3}or_)` (relational post-ops) and allow optional unit words (`taka|minutes?|days?|times`) to be consumed/kept; in `VALUE_ITEM` (`app/translator.py:265`), optionally consume trailing `taka` when matching numeric list elements.

### NW-AUD-03 — `P1` — `event.type` list (`in`) and `either ... or ...` disjunction crash (`422`)
- **Official spec:** `Rule Language §1.7 (p. 7)` (Lists & Grouping) and `§2 (p. 9)` (Event types).
- **Failing inputs:** `EV-01` (`"If the event is either a transfer or a card payment, ..."`), `EV-11` (`"If the event is one of a transfer, an MFS cash-out, or a bill payment, ..."`).
- **Expected AST:** `AnyOf((Compare("event.type", "eq", "TRANSFER"), Compare("event.type", "eq", "CARD_TXN")))` (or `in ["TRANSFER", "CARD_TXN"]`); and `Compare("event.type", "in", ["TRANSFER", "MFS_CASHOUT", "BILL_PAY"])`.
- **Actual:** `CompilationError: No comparison in ...` (HTTP **422**).
- **Root cause:** (1) `VALUE_ITEM` (`app/translator.py:263-267`) does not skip articles (`a`, `an`, `the`) before `ENUM_WORD`, so `take_values` returns empty on `"a transfer, an MFS cash-out, or a bill payment"`. (2) `EVENT_LIST` (`app/translator.py:182,347`) runs globally in `protect()`, collapsing `"a transfer or a card payment"` into `⟦e0⟧` before `Parser` can see `"or"`, then `domain_value` rejects 2 distinct values (`app/translator.py:227`).
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "EV-01 or EV-11"`
- **Scoring dimensions:** Rule engine (14), Facts & features (18), Consequences (12).
- **Minimal repair:** Allow optional `(?:an?|the)\s+` before `ENUM_WORD` in `VALUE_ITEM` (`app/translator.py:266`), and handle `"event is (?:either )?<event_list>"` in `implicit()` / `protect()` to emit `Compare("event.type", "in", [...])` (preserving order and supporting `neq`/`not_in` when negated).

### NW-AUD-04 — `P1` — Exact cardinal count without relational phrase crashes (`422`)
- **Official spec:** `Rule Language §1.4, §1.7`.
- **Failing input:** `NP-01` (`"If the account has made 0 bill payments in the 20 minutes before this one, approve it with no fraud reason, and keep checking the rest."`).
- **Expected AST:** `Compare("f.bills_20m", "eq", 0)`.
- **Actual:** `CompilationError: No comparison in 'the account has made 0 bill payments in the 20 minutes before this one'`.
- **Root cause:** `app/translator.py:577-606` (`comparisons`) only matches explicit `REL_POST`, `REL_PRE`, or `EQUALITY` (`is`/`equals`); bare cardinal counts like `"made 0 bill payments"` or `"had 2 failed logins"` have no matcher.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "NP-01"`
- **Scoring dimensions:** Rule engine (14), Facts & features (18), Consequences (12).
- **Minimal repair:** Add a low-priority fallback matcher in `comparisons()` for `(?:has|have|had|made|sent|did|performed|were|there (?:are|were))\s+(?P<num>\d+)\s+(?:earlier\s+)?(?:...|times)` (excluding window/filter numbers) producing `Match("eq", int(num), ...)`.

### NW-AUD-05 — `P1` — `f.out_new_sum_90m` hijacked by `event.counterparty.first_seen` or marked undefined
- **Official spec:** `Rule Language §2 (p. 14)` (`f.out_new_sum_90m`).
- **Failing inputs:**
  - `FT-39`, `MP-13`: `"...total amount of earlier transfers of the same account to payees with no first-seen date in the 90 minutes before this event..."` -> `undefined.sum_transfer_all_90m`
  - `SG-30`: `"...sum of earlier transfers to new payees (first seen is missing or null) from the same account in the 90 minutes before this event..."` -> `event.counterparty.first_seen >= 45000`
- **Expected AST:** `Compare("f.out_new_sum_90m", "gte", 100000)` / `45000`.
- **Root cause:** Two interacting bugs: (1) `ground()` (`app/translator.py:895-900`) runs `EVENT_FIELD_RULES` **before** `feature()`, so `"first seen"` inside a 90m sum description is hijacked to `event.counterparty.first_seen` before `feature()` ever executes! (2) `first[_ ]seen` in `app/translator.py:765` and `840` lacks hyphen `-` (`first[_ -]seen`).
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "FT-39 or MP-13 or SG-30"`
- **Scoring dimensions:** Facts & features (18), Rule engine (14), Consequences (12).
- **Minimal repair:** Call `feature(text)` **before** `event.counterparty.first_seen` in `ground()` (keeping only `counterparty.mins_since_beneficiary_add` and `counterparty.first_seen_days` ahead of `feature()`), and change `first[_ ]seen` to `first[_ -]seen` in lines 765, 839, 840.

### NW-AUD-06 — `P1` — Unsupported inclusion/exclusion or group-key feature variants hallucinate known features
- **Official spec:** `Rule Language §1.6 item 5 (p. 6)` ("A rule that mentions something the table does not define ... reads a missing fact. Never compute it yourself.").
- **Failing inputs:**
  - `SG-07` (inclusive 60m outgoing sum) -> emitted `f.out_sum_60m` (exclusive!)
  - `PROBE-E` (exclusive 30m payee senders) -> emitted `f.cp_senders_30m` (inclusive!)
  - `PROBE-B` (same-device 10m MFS cash-outs) -> emitted `f.cashouts_10m` (same-account!)
- **Expected AST:** Undefined/non-keyword fact (missing at runtime, not echoed as a registered feature in `facts`).
- **Root cause:** `app/translator.py:812-824` — `feature()` only filters by `include` when `len({s.include for s in candidates}) > 1` and only filters by `key` when `len(candidates) > 1`. When a family has only 1 candidate for a window, explicit contradictory inclusion (`including this event` vs `not counting this one`) or contradictory explicit key (`same device` vs `account`) is silently ignored!
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "SG-07"` and `.venv/bin/python -m pytest -q tests/audit/test_targeted_probes.py -k "probe_b or probe_e"`
- **Scoring dimensions:** Facts & features (18), Rule engine (14), Consequences (12).
- **Minimal repair:** In `feature()` (`app/translator.py:811-828`), if `INCLUDE.search(description)` explicitly requests inclusion and `candidate.include is False`, reject; if `EXCLUDE.search(description)` explicitly requests exclusion and `candidate.include is True`, reject; if an explicit `same (device|card|payee|account|customer)` phrase contradicts `candidate.key`, reject and return `undefined.*`.

### NW-AUD-07 — `P1` — `"usual city"` (`event.customer.home_geo` / `txn.geo_is_home`) misgrounded or crashes (`422`)
- **Official spec:** `Rule Language §2 (p. 10)` (`event.customer.home_geo | The customer's usual city or district.`).
- **Failing inputs:**
  - `EF-10`: `"If the customer's usual city is \"Sylhet\", ..."` -> `Compare("event.geo", "eq", "Sylhet")`
  - `BI-04`: `"If the event was made from the customer's usual city, ..."` -> `CompilationError`
- **Expected AST:** `Compare("event.customer.home_geo", "eq", "Sylhet")` and `Compare("txn.geo_is_home", "eq", True)`.
- **Root cause:** `app/translator.py:854` — `("HOME", r"\bhome\b")` only matches `"home"`, ignoring `"usual city"` / `"usual district"` / `"usual location"`.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "EF-10 or BI-04"`
- **Scoring dimensions:** Rule engine (14), Facts & features (18), Consequences (12).
- **Minimal repair:** Expand `HOME` (`app/translator.py:854`) to `r"\bhome\b|\busual (?:city|district|location|place|geo)\b"`.

### NW-AUD-08 — `P1` — `event.customer.id` silently misclassified as `undefined.the_customer`
- **Official spec:** `Rule Language §2 (p. 10)` (`event.customer.id | The customer.`).
- **Failing input:** `EF-04`: `"Hold it for the analysts as a social engineering scam if the customer is \"C-409\", and keep checking the rest."`
- **Expected AST:** `Compare("event.customer.id", "eq", "C-409")`.
- **Actual AST:** `Compare("undefined.the_customer", "eq", "C-409")`.
- **Root cause:** `app/translator.py:883` checks `the customer is$`, but `parse_leaf()` already stripped `"is \"C-409\""` from `description`, leaving `"the customer"`.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "EF-04"`
- **Scoring dimensions:** Rule engine (14), Consequences (12).
- **Minimal repair:** Update `app/translator.py:883` to `r"customer(?:'s)? (?:id|number)|which customer|^(?:the |this )?customer(?: is)?$"`.

### NW-AUD-09 — `P1` — Undefined attributes hallucinate `event.merchant.id` / `event.account_id`
- **Official spec:** `Rule Language §1.5, §1.6 item 5 (p. 5–6)`.
- **Failing inputs:**
  - `SG-18`: `"If the merchant's fraud rating is more than 7, ..."` -> `Compare("event.merchant.id", "gt", 7)`
  - `PROBE-A`: `"If the customer's account risk score is more than 50, ..."` -> `Compare("event.account_id", "gt", 50)`
- **Expected AST:** Non-keyword undefined fact.
- **Root cause:** `LATE_RULES` (`app/translator.py:868,884`) matches bare `\bmerchant` and `\baccount\b` without rejecting unknown attribute nouns (`score`, `rating`, `tier`, `status`, `limit`, `flag`, `level`, `count`, `average`, etc.).
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "SG-18"` and `.venv/bin/python -m pytest -q tests/audit/test_targeted_probes.py -k "probe_a"`
- **Scoring dimensions:** Rule engine (14), Consequences (12).
- **Minimal repair:** Guard fallback ID rules (`merchant.id`, `account_id`, `card_id`, `device_id`, `agent_id`, `counterparty.account_id`) against unknown attribute nouns (`risk|score|rating|tier|level|limit|status|velocity|average|mean|ratio`) and numeric-only operators when the fact is a string ID unless explicitly typed (`the number`).

### NW-AUD-10 — `P1` — Hyphenated `"first-seen"` misgrounds `event.counterparty.first_seen` to `event.counterparty.account_id`
- **Official spec:** `Rule Language §2 (p. 10)`.
- **Failing inputs:** `OP-19` (`"If the payee's first-seen date is null, ..."`) and `PROBE-C` (`"If the payee's first-seen date is \"2026-12-01\", ..."`).
- **Expected AST:** `Compare("event.counterparty.first_seen", "eq", "2026-12-01")` (and `eq None` for `OP-19`).
- **Actual AST:** `Compare("event.counterparty.account_id", "eq", "2026-12-01")`.
- **Root cause:** `app/translator.py:840` uses `first[_ ]seen` (missing hyphen `-`), so `"first-seen"` falls through to `app/translator.py:861` (`PAYEE` -> `event.counterparty.account_id`).
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_targeted_probes.py -k "probe_c"`
- **Scoring dimensions:** Rule engine (14), Consequences (12).
- **Minimal repair:** Change `first[_ ]seen` to `first[_ -]seen` in `app/translator.py:765,839,840`.

### NW-AUD-11 — `P1` — Greedy `Parser.binary("or")` swallows outer `or` branch in depth-5 nested grouping
- **Official spec:** `Rule Language §1.1, §1.3, §1.7 (p. 4, 7)` ("at most 5 levels of nesting").
- **Failing input:** `LG-12`: `"If all of these are met: the amount is 10000 Taka or more, and any one of these is met: both the customer is in the 60+ age band and it is not the case that either the transfer is sent by INTERNAL or the event was made from the customer's home city, or the bank's analysts have confirmed this payee as a fraudster, then decline it as a social engineering scam, and don't check any further rules."`
- **Expected AST:** `All(amount>=10000, AnyOf(All(age_band=="60+", Not(AnyOf(rail=="INTERNAL", geo_is_home==True))), confirmed_fraud==True))`.
- **Actual AST:** `All(amount>=10000, AnyOf(All(age_band=="60+", Not(AnyOf(rail=="INTERNAL", geo_is_home==True, confirmed_fraud==True)))))` — `confirmed_fraud` was swallowed INSIDE `Not(AnyOf(...))`!
- **Root cause:** `Parser.binary("or")` (`app/translator.py:438-449`) greedily loops over any number of `or`s including `, or`, even after a comma closing the binary `either X or Y` phrase inside a `not`.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "LG-12"`
- **Scoring dimensions:** Rule engine (14), Consequences (12).
- **Minimal repair:** In `Parser.binary()` (`app/translator.py:438-449`), stop consuming after 2 items when the next separator starts with a comma `,` (or limit `both X and Y` / `either X or Y` to 2 operands when inside an outer group of the same conjunction).

### NW-AUD-12 — `P2` — Exponential $O(2^N)$ ReDoS in `OUTRO` regex stalls event loop past 8s timeout
- **Official spec:** `Problem Statement §12 (p. 15)` (8s per-request timeout; single-worker event loop).
- **Failing input:** `"If the amount is 100 Taka or more " + ("and " * 20) + "x, hold it for the analysts as mule activity, and keep checking the rest."` (187 chars; `OUTRO` alone on 22 `"and "`s = 107 chars).
- **Measured timing:**
  - `and * 10` (59 chars): **1.40 ms**
  - `and * 15` (79 chars): **47.71 ms**
  - `and * 18` (91 chars): **383.77 ms**
  - `and * 20` (99 chars): **1,530.77 ms**
  - `and * 22` (107 chars): **6,078.94 ms**
  - `and * 23` (111 chars): **~12,200 ms** (exceeds 8s HTTP timeout and blocks all concurrent sessions on the single Uvicorn worker!)
- **Root cause:** `app/translator.py:140` — `OUTRO = re.compile(r"(?:\s*[,:;]?\s*\b(?:then|and then|and|so|in that case|in which case)\b)*\s*[,:;.]*\s*$")` has ambiguous adjacent `\s*[,:;]?\s*` quantifiers inside `(...)*` with an unanchored start and anchored `$` tail.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_security_audit.py -k "repeated_and_outro"`
- **Scoring dimensions:** Reliability / 8s timeout across concurrent nights if triggered.
- **Minimal repair:** Replace `OUTRO` regex with a linear-time trailing strip loop (or make separators non-overlapping: `r"(?:(?:\s*[,:;]\s*|\s+)\b(?:and then|then|and|so|in that case|in which case)\b)+\s*[,:;.]*\s*$"` applied from the end).

### NW-AUD-13 — `P2` — `f.new_device` misgrounded to `event.device_id`
- **Official spec:** `Rule Language §2 (p. 14)` (`f.new_device`).
- **Failing input:** `MP-19`: `"If the customer's latest earlier device change moved to \"D-x99\", ..."`
- **Expected AST:** `Compare("f.new_device", "eq", "D-x99")`.
- **Actual AST:** `Compare("event.device_id", "eq", "D-x99")`.
- **Root cause:** `app/translator.py:745` (`FIELD_LATEST`) matches `new device|device (?:after|it was moved to|they moved to|they changed to)` but misses `device change (?:moved|switched|changed) to`.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "MP-19"`
- **Scoring dimensions:** Facts & features (18), Rule engine (14).
- **Minimal repair:** Extend `FIELD_LATEST` `new_device` pattern (`app/translator.py:745`) with `device change (?:moved|switched|changed) to`.

### NW-AUD-14 — `P2` — `f.mins_since_sim_swap` misclassified as undefined with `is_missing`
- **Official spec:** `Rule Language §2 (p. 13)` (`f.mins_since_sim_swap`).
- **Failing input:** `OP-17`: `"If the customer's latest SIM swap time in minutes is missing or null, approve it with no fraud reason, and keep checking the rest."`
- **Expected AST:** `Compare("f.mins_since_sim_swap", "is_missing", None)`.
- **Actual AST:** `Compare("undefined.the_customer_s_latest_sim_swap_time_in_minutes", "is_missing", None)`.
- **Root cause:** `MINUTES_AGG` (`app/translator.py:740-743`) misses `"in minutes"` / `"time in minutes"`.
- **Reproduction:** `.venv/bin/python -m pytest -q tests/audit/test_independent_compiler.py -k "OP-17"`
- **Scoring dimensions:** Facts & features (18), Rule engine (14).
- **Minimal repair:** Add `|\bin minutes\b` to `MINUTES_AGG` (`app/translator.py:740-743`) when `window is None`.

### NW-AUD-15 — `P2` — `docs/SPEC.md` vs `app/validation.py` mismatch on `MFS_CASHOUT` `device_id`
- **Official spec:** `Problem Statement §7.2–§7.3 (p. 8)` vs `Rule Language §2 (p. 12)` (`f.dev_big_60m`).
- **Root cause:** `docs/SPEC.md:123` states `"The feature supports device-tagged cash-outs if the organizers confirm that field"`, and `app/features.py:130` includes `CASH`, **but** `app/validation.py:112,143` projects `MFS_CASHOUT` through `SCHEMAS["MFS_CASHOUT"]`, which drops any `device_id` before `Event.data` is stored.
- **Minimal repair:** Either explicitly align `docs/SPEC.md` with `Problem Statement §7.2` ("Ignore unlisted fields") or, if organizers confirm optional `device_id` on `MFS_CASHOUT`, preserve optional string `device_id` in `app/validation.py` similarly to `memo`.

### NW-AUD-16 — `P3` — Synchronous compilation inside `async def compile()` without ruleset size bound
- **Root cause:** `app/translator.py:971-983` runs synchronous `translate()` in a loop on the single event loop without yielding or capping rule count. Benign for realistic rulesets (100 cold rules compiled in 91.54 ms total), but amplifies any regex stall (like `NW-AUD-12`).
- **Minimal repair:** Fix `NW-AUD-12` first; optionally yield (`await asyncio.sleep(0)`) every N rules if rulesets are large.

---

## 4. Security & Prompt Injection Audit Results

Executed via `.venv/bin/python -m pytest -v tests/audit/test_security_audit.py`:
- **Spec-valid adversarial data (9/9 PASSED):**
  - Instruction-override prompt injection in quoted `memo` -> preserved literally as data.
  - Competing `approve` / `decline` / `freeze the account` / `don't check any further rules` / `keep checking the rest` inside quoted `contains_any` list -> ignored by outcome extractor, preserved as data.
  - Nested grouping words (`both ... and either ... or it is not the case that all of these:`) inside quotes -> preserved as data.
  - Bangla & mixed-script UTF-8 strings (`"টাকা পাঠাও এখনই"`, `"bKash পিন দিন"`) -> preserved accurately.
  - Empty quoted string `""` in `eq` and `contains_any` -> accepted.
  - Reserved placeholder brackets `⟦q0⟧ ⟦o⟧ ⟦l0⟧ ⟦A0⟧` inside quoted literals -> accepted as data (not falsely rejected).
  - Code/SQL/template injection payloads (`__import__('os')...`) inside quotes -> inert data.
  - Curly quotes inside straight quotes -> accepted as data.
  - Full HTTP `/decide` pipeline with injection-laden `memo`, `counterparty.name`, and extra fields -> stays inert throughout ledger, facts, and decision.
- **Robustness & DoS boundary (11/12 PASSED, 1 FAILED):**
  - Unmatched quotes -> `CompilationError` (PASS).
  - Unquoted `⟦q0⟧` reserved markers -> `CompilationError` (PASS).
  - Depth > 5 nesting -> `CompilationError` (PASS); 500x `it is not the case that` -> `CompilationError` in 13.9 ms, no unhandled `RecursionError` (PASS).
  - >20,000-char rule text -> rejected fast (PASS).
  - Nested parens (3000x = 92.6 ms), repeated event lists, repeated quotes (1500 items), repeated commas (5000x) -> all < 0.5s (PASS).
  - Malformed JSON, JSON array, `NaN`, invalid UTF-8, deep JSON, bool-as-int (`seq: true`, `amount: true`), int-as-bool (`success: 1`), extra ignored fields -> all handled per spec (PASS).
  - **FAIL (`NW-AUD-12`):** `OUTRO` regex ReDoS takes **1.59s** on 20 `"and "`s (187 chars), **6.08s** on 22 `"and "`s, and **>12s** on 23 `"and "`s.

---

## 5. Deterministic Backend & Concurrency Audit Results

Executed via `.venv/bin/python -m pytest -v tests/audit/test_backend_audit.py` (**11/11 PASSED in 0.50s**):
- **Ledger:** Simultaneous withdrawals exceeding balance (5x 3000 on 10000 -> 3 APPROVE, 2 `INSUFFICIENT_FUNDS`, balance 1000); `HOLD` + `LEGIT` internal transfer conservation; `HOLD` + `FRAUD` release; repeated `LEGIT` and `FRAUD` verdicts produce no double credit/refund; `FRAUD` verdict on non-held transfer has no money effect and sets `counterparty.confirmed_fraud=True`; frozen account receives `SALARY_CREDIT` and declines outgoing with `ACCOUNT_FROZEN`; hold capacity exhaustion yields `APPROVE` + `HOLD_CAPACITY_EXCEEDED` preserving `matched_rules`, is NOT restored by verdict resolution, and resets at the next Dhaka clock hour.
- **Session ordering & isolation:** 30-request OOO burst + concurrent interleaved session sharing identical `account_id` (`A-1`) and `customer_id` (`C-1`) remained 100% isolated; OOO `RULES_UPDATE` applied in exact `seq` order; duplicate after rule change replayed original response; concurrent in-flight duplicates shared one execution without double-debit; conflicting in-flight and completed duplicates returned `409 PAYLOAD_MISMATCH`; invalid (400) event did not consume `seq`, allowing corrected retry; gap expiry skipped dropped `seq` and late arrival received `409 STALE_SEQ`; failed `SESSION_START` (422) retained config/accounts/default with 0 rules and replayed 422 on duplicate; failed `RULES_UPDATE` (422) retained prior ruleset and replayed 422 on duplicate.
- **Facts, features & operators:** Exact `[t - W, t]` cutoff inclusive and 1-second outside exclusive verified; declined events appear in history; new rules after `RULES_UPDATE` read prior night history; inclusive vs exclusive features (`f.out_sum_30m_inc` vs `f.out_sum_30m`); missing group key returns `null` (not `0`); count `0` vs missing `max` (`null`); latest transfer with missing memo yields `f.last_memo = null` (does not fall back to older memo); strict operator/type checks (`neq`/`not_in` false on missing, `Not(eq)` true on missing, `True != 1`, mixed-type lists, empty `not_in`, NFC/NFD Unicode, midnight Dhaka calendar rollover for `counterparty.first_seen_days`). All 49 feature definitions in `app/features.py` were manually verified row-by-row against `Night_Watch_Rule_Language.pdf` §2 with 0 discrepancies.

---

## 6. Live Single-Worker Uvicorn Latency Measurements

Executed via `.venv/bin/python tests/audit/bench_live_server.py` against a live single-worker `uvicorn app.main:app --workers 1` over `127.0.0.1` TCP *(synthetic local benchmark; NOT an official grader test)*:

| Scenario | Requests | Min (ms) | p50 (ms) | p95 (ms) | Max (ms) | Status / Consistency |
|---|---:|---:|---:|---:|---:|---|
| `GET /health` | 1 | 22.40 | 22.40 | 22.40 | 22.40 | `200 {"status":"ok"}` |
| 30 concurrent OOO requests in 1 session | 30 (+start 4.06ms) | 19.09 | 26.38 | 32.52 | 32.68 | 100% consistent (`balance_after=70000`) |
| 6 concurrent sessions (shared `A-1`/`C-1`, OOO waves + `RULES_UPDATE`) | 36 | 5.41 | 24.03 | 51.58 | 52.05 | 100% consistent across all 6 nights |
| Official 1500 ms gap expiry (`seq=3` waits for dropped `seq=2`) | 1 | — | — | — | 1506.54 | `200`, `balance_after=17500` |
| Late dropped `seq=2` arrival after expiry | 1 | — | — | — | 3.82 | `409 {"error":"STALE_SEQ"}` |
| 20 concurrent spoken rulesets (100 cold-cache rules) | 20 | 25.44 | 77.05 | 91.54 | 91.54 | 20/20 `200 ACK` |

**Timeouts:** `0` | **Unexpected HTTP status codes:** `0`.

---

## 7. Official Night 0 Regression Result

- Command: `NIGHT_WATCH_REPLAY_NIGHT0=1 .venv/bin/python -m pytest -q tests/test_night0.py`
- Result: **2 passed in 0.21s** (all graded fields match `Night_Watch_Night_0.json` verbatim).

---

## 8. Specification Ambiguities (Confirmed Genuinely Silent in Official PDFs)

After full page-by-page review of `Night_Watch_Problem_Statement.pdf` (17 pp.) and `Night_Watch_Rule_Language.pdf` (16 pp.):

1. **Conflicting decisions from multiple matched rules (GENUINELY SILENT):**
   - Neither PDF defines a tie-breaker when Rule A (`stop: false`) and Rule B both match with different `then.decision` values (e.g. `HOLD` followed by `DECLINE`, or `APPROVE` followed by `HOLD`).
   - Problem Statement §10.2 Step 6 (`"The final decision is DECLINE and any matched DECLINE rule has \"freeze\": true"`) implies multiple rules can match, and is compatible with either severity precedence (`DECLINE > HOLD > APPROVE`) or multiple `DECLINE` rules matching.
   - **Current implementation (`app/rules.py:98`):** First-match wins (`matches_[0].then.decision`). This is NOT a confirmed spec violation, but carries scoring risk if hidden nights pair a `HOLD (stop=false)` rule at lower priority number with a `DECLINE` rule at a higher priority number.
2. **Repeated reason codes and `NONE` aggregation (GENUINELY SILENT):**
   - Problem Statement §8.2 says only: `"From the matched rules, or one system code from the pipeline. Order matters. ['NONE'] when there is nothing to report."`
   - Neither PDF states whether duplicate reason codes across multiple matched rules are deduplicated (preserving first appearance) or kept with duplicates, nor whether `"NONE"` from a matched rule is stripped when another matched rule supplies a fraud reason.
   - **Current implementation (`app/rules.py:99`):** Keeps `[rule.then.reason for rule in matches_]` verbatim (retains duplicates and `NONE`).
3. **`MFS_CASHOUT` `device_id` vs `f.dev_big_60m` (CROSS-DOCUMENT DISCREPANCY):**
   - Problem Statement §7.3 omits `device_id` on `MFS_CASHOUT` and §7.2 instructs: `"Fields that are not listed in this document may appear on any event. Ignore them."` Rule Language §2 p. 10 also lists `event.device_id` only for `(transfer, login, password reset)`. Yet Rule Language §2 p. 12 defines `f.dev_big_60m` over `(TRANSFER, MFS_CASHOUT)` keyed by `device_id`.
   - Under Rule Language §1.6 item 3, any event missing `device_id` cannot match a `device_id` group (so `f.dev_big_60m` is `null` on `MFS_CASHOUT` and skips past `MFS_CASHOUT`s without `device_id`). Note defect `NW-AUD-15` regarding `docs/SPEC.md` vs `app/validation.py`.

---

## 9. Prioritized Minimal Repair Recommendations (For Next Phase)

1. **Fix `NW-AUD-01` (`app/translator.py:924`)** — Expand negated phrasing in `implicit()` for `txn.geo_is_home` (prevents inverted fraud decisions).
2. **Fix `NW-AUD-02` (`app/translator.py:549,265`)** — Allow unit words (`Taka`, `days`, `minutes`, `times`) after exact `eq`/`neq` and numeric `in`/`not_in` values (eliminates 422s).
3. **Fix `NW-AUD-03` (`app/translator.py:266,347`)** — Allow articles before enum words in `VALUE_ITEM` and compile `"event is (?:either )?<event_list>"` to `event.type in [...]` (eliminates 422s on `EV-01` & `EV-11`).
4. **Fix `NW-AUD-04` (`app/translator.py:577-606`)** — Add exact cardinal count matcher for `"made 0 bill payments"` (`NP-01`).
5. **Fix `NW-AUD-05` & `NW-AUD-10` (`app/translator.py:765,839,840,895-900`)** — Support hyphenated `first-seen` and run `feature()` before `event.counterparty.first_seen` in `ground()`.
6. **Fix `NW-AUD-06` (`app/translator.py:811-828`)** — Enforce explicit inclusion/exclusion and explicit group-key checks even when `len(candidates) == 1`.
7. **Fix `NW-AUD-07` & `NW-AUD-08` (`app/translator.py:854,883`)** — Support `"usual city|district"` in `HOME` and bare `"the customer"` in `event.customer.id`.
8. **Fix `NW-AUD-09` (`app/translator.py:868,884`)** — Reject unknown attribute words (`risk score`, `fraud rating`, etc.) before fallback ID rules.
9. **Fix `NW-AUD-11` (`app/translator.py:438-449`)** — Prevent greedy `either ... or ...` from absorbing comma-delimited outer `or` branches.
10. **Fix `NW-AUD-12` (`app/translator.py:140`)** — Eliminate exponential backtracking in `OUTRO`.
11. **Fix `NW-AUD-13`, `NW-AUD-14`, `NW-AUD-15`** — Broaden `f.new_device` and `f.mins_since_sim_swap` `is_missing` patterns, and reconcile `docs/SPEC.md:123` with `app/validation.py:112`.

---

## 10. Remaining Untested Areas

- Multi-hour sustained memory/GC profile under hundreds of completed sessions (in-memory `Coordinator.sessions` retains all completed sessions for the process lifetime; fine for a single grading run unless memory-constrained on a tiny free-tier host).
- Public HTTPS deployment, reverse-proxy timeouts, TLS, and cold-start health readiness (out of scope for local P03 audit).
- Organizer clarification on the two silent aggregation policies (conflicting decisions & duplicate reason codes) if any Q&A channel exists.
- Real hidden grader nights (inaccessible by design; never probed).
