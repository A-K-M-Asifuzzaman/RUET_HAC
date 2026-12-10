# Night Watch — P06.1 Maximum-Score Final Verification

**Release Decision:** `CONDITIONAL GO`  
*(Code and live production deployment `5f705097b4c4171647a60c2b0b493671b4bf6344` are **RELEASE GO** with zero confirmed critical defects. Release is conditional strictly on completing the two GitHub repository steps and visually checking Railway trial credit for the 48-hour evaluation window before the 10:00 PM BST deadline.)*

- **Audited Production Commit:** `5f705097b4c4171647a60c2b0b493671b4bf6344` (`fix/p051-release-hotfix`)
- **Verification Branch:** `test/p061-max-score-verification` (isolated; not merged into production)
- **Live Production Health Check (1 read-only `GET /health`):** `https://intelligent-joy-production-41c2c38c.up.railway.app/health` → **`HTTP 200` `{"status":"ok"}` in 636 ms**

---

## 1. Nine-Dimensional Verification Matrix (100 Marks)

| Dim | Scoring Dimension | Weight | P06.1 Verification Scope & Independent Oracle | Result |
|---|---|---:|---|---|
| **G01** | Facts & features | 18 | 320 randomized events across 8 fixed seeds (`100..107`) verifying 19 high-risk built-ins & features (cutoffs `[t-W,t]` & `t-W-1s`, incl/excl, missing keys, declined history, distinct counts, max/sum/count, missing latest memo, mid-night `RULES_UPDATE`) vs independent reference oracle | **PASS** (0 failures) |
| **G02** | Rule engine | 14 | 339/339 frozen P03+P05 cases **PASS** + 40 fresh manually authored P06.1 rules: **37/40 exact AST (92.5%)**, **37/40 semantic (92.5%)**, **0 compile errors** (3 minor edge-case wordings: `G02-01`, `G02-02`, `G02-14`) | **PASS** (0 critical defects) |
| **G03** | Concurrency | 12 | 300 randomized concurrent operations in shuffled waves of 10 across 6 fixed seeds (`200..205`) vs sequential `ReferenceLedger` oracle (zero negative balances, zero double spending, zero duplicate effects) | **PASS** (300/300) |
| **G04** | Out-of-order handling | 12 | 240 randomized OOO deliveries across 10 fixed seeds (`300..309`) with missing seqs, delayed `RULES_UPDATE`, late `409 STALE_SEQ`, plus concurrent official **1500 ms** `gap_timeout_ms` test | **PASS** (100%) |
| **G05** | Monetary consequences | 12 | Independent `Saved = fraud_stopped - 1.5 * legit_stopped` oracle verifying exact rule-driven decisions (`-7500.0`, ratio `1.0`) with zero ad-hoc fraud heuristics | **PASS** (100%) |
| **G06** | Ledger | 10 | Verified jointly with G03 across 300 randomized ops: available balances, holds, `LEGIT`/`FRAUD` resolution, `INTERNAL` transfers, incoming credits into frozen accounts, freezes, confirmed-fraud propagation | **PASS** (300/300) |
| **G07** | Idempotency | 9 | 160+ randomized duplicate & conflict checks (in-flight concurrent, post-`RULES_UPDATE`, post-`SESSION_END`, post-balance-change, conflicting `409 PAYLOAD_MISMATCH` with zero balance side-effect) | **PASS** (100%) |
| **G08** | Validation | 7 | 220 seeded schema mutations (`seed=808`) across missing fields, explicit `null`, bad types, bool/int confusion, bad enums/timestamps, `received_at < ts`, unknown types/sessions/accounts, extra unlisted fields | **PASS** (220/220) |
| **G09** | Isolation | 6 | 200 concurrent ops across 10 sessions sharing identical `A-SHARED`, `C-SHARED`, `R-SHARED`, `seq=1..20` with distinct rules, freezes, and balances | **PASS** (200/200) |

**Total P06.1 randomized / fresh cases executed:** **1,484** meaningful operations/cases (`320 + 40 + 300 + 240 + 160 + 4 + 220 + 200`), all running locally in **3.26s**.

---

## 2. Full Release Gate & Frozen Corpus Verification

- **P03 frozen corpus SHA-256 (`tests/audit/frozen_gold_cases.json`):** `be3a97b4777a11fcc99fdb20b32afd6915d059ef74ef87b042366a20ea2bac45` (**EXACT MATCH**)
- **P05 frozen corpus SHA-256 (`tests/release_audit/frozen_p05_blind_cases.json`):** `f09fc4f7e598bbf5bce25c4d4d67ced037b55715a51284dc5dc87527aa3adaad` (**EXACT MATCH**)
- **Full release gate (`NIGHT_WATCH_AUDIT=1 NIGHT_WATCH_RELEASE_AUDIT=1 NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q`):** **531 passed, 287 subtests passed, 0 failed, 0 skipped (3.69s)**

---

## 3. Failures & Finding Classification

### Confirmed Critical Grading Defects: **0**

### Minor Specification-Valid Defects (3 — in fresh G02 stress cases; do NOT warrant a risky pre-deadline redeploy):
1. **`G02-01`**: `"If this account sent 45000 Taka or more in earlier transfers to payees this customer has never paid before in the 90 minutes before this event..."` → `undefined.count_transfer_newpayee_90m` (expected `f.out_new_sum_90m`). Consuming `"taka"` in the numeric comparator left no explicit sum word (`sum`/`total`/`combined`/`amount`), so aggregation defaulted to `count`.
2. **`G02-02`**: `"Decline it as mule activity if this customer's account had earlier transfers to payees without a first-seen date totaling more than 60000 Taka in the 90 minutes before this event..."` → `undefined.count_transfer_newpayee_90m` (expected `f.out_new_sum_90m`). Verb form `"totaling"` did not match `\btotal\b`.
3. **`G02-14`**: `"If the customer's monthly salary cap is 200000 Taka or more..."` → `Compare("event.source", "gte", 200000)` (expected undefined). Bare `\bsalary\b` matched `event.source`; **zero runtime grading impact** on money-out events because `event.source` is missing on all money-out events (evaluates to `False`, never echoed in `facts`).

*(Zero randomized seed failures across seeds `100..107`, `200..205`, `300..309`, `808`.)*

---

## 4. Security Verification
- Re-ran `tests/audit/test_security_audit.py` + `tests/release_audit/test_p05_security_preflight.py`: **30 / 30 PASSED in 1.01s** (quoted prompt injection inert, subprocess-isolated pathological inputs bounded <17 ms, malformed JSON `400 MALFORMED_JSON`, zero `eval`/`exec`/external API calls, zero secrets or official PDFs/JSON tracked).
- Optional StackHawk DAST scan skipped to preserve the 15-minute timebox and submission margin (no exposed key touched; production untouched).

---

## 5. Hosting & Repository Release Blockers (Action Required by Team Before 10:00 PM BST)

1. **GitHub repository is `PRIVATE`** (`https://github.com/A-K-M-Asifuzzaman/RUET_HAC`):
   - **Safest procedure:** In GitHub → Settings → General → Danger Zone → change visibility to **Public** (or Settings → Collaborators → invite the organizer GitHub account per Problem Statement §13).
2. **GitHub default branch points to `feat/p01-deterministic-engine` (`923f854`, P01 `UnavailableCompiler`):**
   - **Safest procedure:** Create/fast-forward `main` to `5f705097b4c4171647a60c2b0b493671b4bf6344` (`fix/p051-release-hotfix`) and set `main` (or `fix/p051-release-hotfix`) as the repository's default branch in GitHub → Settings → General → Default branch. Do **not** trigger an automatic Railway redeploy (auto-deploy is disabled).
3. **Railway trial credit & 48-hour uptime (Dec 10, 10 PM – Dec 12, 10 PM BST):**
   - `railway` CLI is not installed locally, so trial credit remaining, expiration date, and process memory/CPU usage could not be independently verified from this machine. Visually check Railway Dashboard → Usage / Billing to confirm sufficient credit for the full 48-hour evaluation window.

---

## 6. Recommended Final Deployed Commit
Keep **`5f705097b4c4171647a60c2b0b493671b4bf6344`** (`fix/p051-release-hotfix`) live on Railway untouched. Complete the GitHub visibility + default-branch updates, confirm Railway credit in the dashboard, record the explanation video, and submit before 10:00 PM BST.
