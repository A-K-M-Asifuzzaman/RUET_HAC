# Night Watch

Deterministic banking and rule execution for RUET Byte City AI Hackathon, Mission 01.

## Setup

Python 3.11 or later.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## Local service

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
curl -fsS http://127.0.0.1:8000/health
```

Run one worker and one replica. Each worker has its own in-memory session state, which is lost on restart. `GET /health` returns `{"status":"ok"}`. `POST /decide` accepts one JSON event and returns its decision, acknowledgment, or error.

For hosting, install `requirements.txt` and use the platform's `PORT` when supplied.

```sh
python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```

## Verification

```sh
python -m pytest -q
python -m pytest -q tests/audit
```

The Night 0 replay sends HTTP requests through ASGI with the production compiler and uses the practice file's concurrent wave order. Place the organizer's JSON at `Night_Watch_Night_0.json` or set `NIGHT_WATCH_NIGHT0_PATH`. Run the replay with the following command.

```sh
NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q tests/test_night0.py
```

Set `NIGHT_WATCH_ASGI_APP=module:app` if the compiler is wired into a separate ASGI entry point.

## Architecture and status

`main` handles HTTP and `validation` projects the wire fields. `session` sequences each night and caches replies. `ledger` applies banking effects, `features` reads the current event and history, and `rules` evaluates the typed AST. The compiler boundary and failure behavior live in `compiler`. `translator` is the production spoken-rule compiler, wired as the default in `app.main.create_app()`, so a plain `uvicorn app.main:app` runs it. Tests can still inject a `Compiler`.

### Production rule compiler

`app/translator.py` is deterministic, local, and dependency-free. Rule text is treated as untrusted data. The compiler parses it with token scanners and fixed patterns, then grounds descriptions against a closed registry. Nothing in it is evaluated or executed.

1. **Lexical.** Double-quoted literals (straight or curly) are replaced by placeholders before any other processing. Their case, spacing, Bangla, and empty strings are kept exactly. Grammar outside quotes is NFC-normalized and lower-cased, and apostrophes and dashes are unified. Text containing the reserved placeholder brackets outside quotes is rejected.
2. **Outcome.** The decision verb, one reason phrase, the freeze phrase, and exactly one stop or continue phrase are found outside literals and removed. This works for outcome-first, outcome-last, and multi-sentence rules. If a grammar word such as "all hold:" repeats a decision verb, the verb that takes an object ("hold it") wins.
3. **Condition isolation.** Intro and outro filler such as "if", "when", "then", and "Once that matches" is stripped. A suffix scan handles trailing connectors without regex backtracking.
4. **Protection.** Parentheses, "X or more" and "or less" wording, "missing or null", age bands, value lists ("is one of", "is none of", "contains any of these, ignoring case"), the empty-list and empty-group phrases, and event-type enumerations ("transfers, MFS cash-outs, card payments or bill payments") become tokens. Conjunctions inside them can never split a condition.
5. **Grouping.** A recursive-descent parser handles "both … and …", "either … or …", "all of these:", "any one of these:", counted lists ("three things come together: …"), and "it is not the case that …". It also handles nesting and top-level and/or lists, never mixing "and" with "or" in one list.
6. **Leaves.** Each leaf separates its comparison from its fact description. The comparison covers `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains_any`, and `is_missing`, with typed values: "the number 1", "the string \"7000\"", true, false, null, large and negative integers. Filter constants inside a feature description, such as "of at least 10000 Taka each" or "of 100 Taka or less", are not taken as thresholds. The description is grounded by aggregation, event types, window, filter, field, inclusion of the current event, and group key against all 49 features. It is also checked against ordered patterns for the 8 built-ins and 36 event fields, including enum words such as "sent by RTGS", "elderly", "aged 60 or more", and "online".
7. **Unknown facts.** A recognized history measure over a window or mix the table does not define, such as failed logins over 15 minutes or outgoing count over 40 minutes, compiles to an `undefined.*` fact. So does a description nothing in the table matches, such as a "risk score". Under Rule Language §1.6 item 5 these read as missing. They are never mapped to the nearest supported window.
8. **Validation and cache.** The existing `compile_rules` validates metadata and AST before installation. Translations are cached with `lru_cache(4096)` by exact text and compiler version. Frozen AST nodes are shared and rule metadata is attached per ruleset. An enabled rule that cannot be translated fails the whole ruleset with a 422. A disabled rule that cannot be translated is installed as an inert placeholder, because disabled rules are never evaluated and never report facts.

Runtime needs only Python 3.11 or later and `requirements.txt`. There are no model downloads, network calls, or API keys. No LLM fallback is implemented, because no authorized runtime provider credentials exist. The compiler never contacts external services.

### P02 evidence (December 10, 2026, local)

| Check | Result |
| --- | --- |
| `python -m pytest -q` | 74 passed, 1 skipped (env-gated replay), 287 subtests |
| Gold ASTs (`tests/test_translator.py`) | 124 hand-written conditions × 2 outcome templates, 5 outcome forms, injection, rejection, and boundary tests. Every official feature, built-in, and event field is named at least once (asserted) |
| Held-out paraphrases (`tests/test_heldout.py`) | Round 1: 34/35 on first run, now 35/35. The fixes were "all hold:" misread as a decision and "MFS agents" without "cash-out". Round 2: 20/20 on first run |
| Production HTTP (`tests/test_production.py`) | Start and update, 422 replay, default after a failed start, previous rules kept after a failed update, injection literals, strict types, `neq`/`not_in` versus `not` on missing facts, 20 concurrent sessions |
| Official Night 0, ASGI replay | Passed, all graded fields |
| Official Night 0, live single-worker Uvicorn over TCP | All 7 deliveries matched, including the out-of-order wave. Latency in ms by seq: 6.5, 0.7, 1.4, 12.4 (waits for seq 3), 2.3, 0.7, 0.8 |
| Compile latency | Night 0 R-1 cold 5.0 ms including first regex warm-up. R-2 cold 1.6 ms, cached 0.12 ms. Per rule cold: median 0.21 ms, p95 0.55 ms. A 30-rule ruleset compiles in 8.7 ms cold, and 20 of them concurrently in 8.4 ms. Evaluation with 500 history events takes 0.77 ms |
| Adversarial input | 308 random and pathological texts up to 20,000 characters. Worst case was 53 ms after quadratic lookaheads were anchored (it was 11.4 s before). Only `CompilationError` was raised |

### P04 verification

The unchanged P03 audit passed all 287 tests. The frozen corpus scored 249/249 exact and semantic, with zero compilation failures. The official Night 0 replay and 50 additional spoken cases passed. See [P04 repair evidence](docs/P04_REPAIR.md) for isolated security measurements, live latency, and verification commands.

### P05.1 release verification

P03 scored 249/249 and P05 scored 90/90 for exact AST and semantic equivalence, with zero compilation failures. The combined suite passed 531 tests and 287 subtests on both Python 3.11 and 3.12. Official Night 0, three synthetic nights, both security suites, and the production HTTP preflight passed. [P05.1 hotfix report](docs/P051_HOTFIX.md)

Use one worker and one replica with public HTTPS. Keep the service awake throughout evaluation and avoid restarts because session state is process-local. The runtime requires no external credentials. The verified path installs `requirements.txt` and uses the hosting command above.

### P06.2 precision repair

This repair fixed three audit findings. Monetary totals over transaction history now map to sum features, both when the compared value is in Taka and when the rule says "totaling" or "totalled". A salary-related description maps to `event.source` only when it names the salary's source or payer; other salary measures become undefined facts. With all audit gates enabled, 577 tests and 287 subtests passed with none skipped. P03 scored 249/249, P05 90/90 and the P06.1 fresh cases 40/40, for both exact AST and semantic accuracy. Both frozen corpus checksums are unchanged.

P06.2.1 closed the last documented compiler gap. A word-first comparison such as "more than 20000 Taka" used to drop the Taka unit, so the compiler read a money total as a count. It now keeps the unit, so "at least", "no more than", "greater than" and similar wordings ground to the correct sum feature, for example `f.out_sum_30m`, `f.out_new_sum_90m` or `f.cust_amt_60m`. Combinations the feature table does not define still become undefined facts. One example is transfers plus MFS cash-outs only, since `f.out_sum_*` covers all four outgoing types. Another is a 45-minute window. In `tests/test_p0621_money.py`, 17 targeted cases with hand-written ASTs cover word-first and number-first totals, counts, per-event amount filters, maximum-amount features, unsupported windows, and unknown money attributes. With all four audit gates on, 594 tests and 287 subtests passed with none skipped. P03 is 249/249, P05 is 90/90 and P06.1 is 40/40 on both exact and semantic measures, and both frozen corpus hashes are unchanged. The clean-process HTTP preflight passed.

A local HawkScan of the candidate (StackHawk scan d261d0b5) returned one Low finding: `X-Content-Type-Options` is missing on `GET /health`. The scan passed its threshold, and the finding is left unfixed.

### Final keyword-table compliance

This hotfix fixed five findings from the keyword table. "(and this one)" now counts as explicit inclusion of the current event for inclusive features such as `f.agents_90m`, `f.card_max_120m`, `f.out_sum_30m_inc` and `f.senders_15m`. "The account's age in days" maps to `event.customer.account_age_days`, and negative integers are kept. "Days since the customer's last activity" maps to `event.customer.last_active_days`. "City or district" and "city/district" are read as one location rather than as an OR. A saved payee's bank, name or account maps to `event.beneficiary.*`, while ordinary payee fields stay on `event.counterparty.*`. In `tests/test_final_keyword_compliance.py`, 18 cases with hand-written expected ASTs cover the fixes and counterexamples. With all four audit gates on, 612 tests and 287 subtests passed with none skipped. P03 is 249/249, P05 90/90 and P06.1 40/40 on both exact and semantic measures, and the frozen hashes are unchanged.

### Limitations

- The parser covers the conventions of Rule Language §1.7 and the paraphrases above. It cannot guarantee every hidden wording. A phrase it cannot structure fails the ruleset with a 422 rather than guessing. Pronoun-only references such as "it happened 30 minutes ago" with no event named are not resolved.
- A description that matches no keyword at all becomes an `undefined.*` fact that reads as missing, per the rule language. If the description actually meant a supported fact in wording the registry lacks, that leaf is wrong but the rest of the ruleset still applies.
- `undefined.*` facts are not listed in `facts`, which follows P01's output policy for recognized keywords only.
- If a feature description says nothing about the current event, the parser assumes it is excluded. Features that include the current event require that inclusion to be stated. Explicit grouping keys and inclusion must agree with the feature definition.
- If text falls into two condition fragments on either side of the outcome, the fragments are combined with `all`.

AI tools used include OpenAI Codex for P01, P04, and P05.1 specification analysis, implementation, and tests. The project also used Claude Code (Anthropic) and Google Antigravity/Gemini. Claude Code contributed the P02 compiler and its tests. Gold and held-out ASTs were written by hand from the keyword table, not generated by the compiler.
