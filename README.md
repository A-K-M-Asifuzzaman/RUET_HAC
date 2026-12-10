<p align="center">
  <img src="docs/assets/hero.svg" alt="Night Watch: deterministic fraud detection and real-time banking rule execution" width="100%">
</p>

<p align="center">
  <img src="docs/assets/badges/python.svg" alt="Python 3.11 and 3.12" height="22">
  <img src="docs/assets/badges/fastapi.svg" alt="FastAPI" height="22">
  <img src="docs/assets/badges/uvicorn.svg" alt="Uvicorn, one worker" height="22">
  <img src="docs/assets/badges/compiler.svg" alt="Deterministic compiler" height="22">
  <img src="docs/assets/badges/ast.svg" alt="Typed AST rules" height="22">
  <img src="docs/assets/badges/sequencing.svg" alt="Async sequencing" height="22">
  <img src="docs/assets/badges/ledger.svg" alt="Stateful ledger" height="22">
  <img src="docs/assets/badges/tests.svg" alt="612 tests passed locally" height="22">
  <img src="docs/assets/badges/railway.svg" alt="Hosted on Railway" height="22">
  <img src="docs/assets/badges/llm.svg" alt="LLM-free runtime" height="22">
</p>

<p align="center">
  <a href="#executive-overview">Overview</a> ·
  <a href="#system-architecture">Architecture</a> ·
  <a href="#natural-language-rule-compiler">Compiler</a> ·
  <a href="#event-sequencing-and-concurrency">Sequencing</a> ·
  <a href="#decision-engine">Decisions</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#api">API</a> ·
  <a href="#verification">Verification</a> ·
  <a href="#deployment">Deployment</a>
</p>

<p align="center"><sub>The badges are static images stored in this repository. They are not live CI status. The test count comes from a local run of candidate commit <code>a721c24</code>.</sub></p>

## Executive overview

Night Watch is our entry for **RUET Byte City AI Hackathon, Mission 01**. It is an HTTP service that plays one banking night at a time. Analysts write fraud rules in spoken English, and events arrive out of order, duplicated and concurrently. For every money event, the service must return the same decision, balance and explanation that a careful bank would.

What makes it hard:

- **Rules are untrusted natural language.** The service must turn them into exact, typed conditions and never execute them.
- **Delivery is unreliable.** Events can arrive out of order, more than once, or never, but must be applied strictly in sequence.
- **Every decision moves money.** Holds, freezes and verdicts change balances, so a duplicate or a race costs real Taka.

Night Watch handles this with a **deterministic compiler** that turns spoken rules into typed ASTs, a **per-session sequencer** with a pending buffer, gap timeout and byte-exact replay cache, and a **ledger** that applies every effect exactly once. Nothing calls a model at runtime.

## Engineering at a glance

| Area | Detail |
| --- | --- |
| **Runtime** | Python 3.11+, FastAPI, Uvicorn: one worker, one replica |
| **Endpoints** | `GET /health`, `POST /decide` |
| **Rule compiler** | ~1,100 lines, deterministic, no dependencies, no network, versioned `lru_cache` |
| **Rule model** | Typed AST: `all`, `any`, `not` and 10 comparison operators with strict types |
| **Fact registry** | 49 history features, 8 built-in facts, 36 event fields ([FEATURES.md](docs/FEATURES.md)) |
| **Sequencing** | Per-session pending buffer, drain task, `gap_timeout_ms`, 409 `STALE_SEQ` |
| **Idempotency** | Completed replies cached per seq and replayed byte for byte; 409 `PAYLOAD_MISMATCH` for a conflicting payload |
| **State** | In memory, owned by one `Session` per night; no database or queue |
| **Tests** | 612 passed and 287 subtests on `a721c24`, all four audit gates, 0 skipped |
| **Compiler corpora** | P03 249/249 · P05 90/90 · P06.1 40/40, exact AST and semantic |
| **Deployed** | Railway, commit `8e5ea05`: 9/9 remote checks, Night 0 7/7 |

## System architecture

<p align="center"><img src="docs/assets/system-architecture.svg" alt="Request path from the HTTP client through FastAPI, validation, the session coordinator, the sequencer, the compiler, the evaluator and the ledger to the cached response" width="100%"></p>

```mermaid
flowchart TD
    Client["HTTP client"] --> Main["FastAPI: strict JSON"]
    Main --> Val["Schema validation"]
    Val --> Coord["Session coordinator"]
    Coord --> Seq["Per-session sequencer"]
    Seq --> Proc{"Event kind"}
    Proc -->|"rules"| Comp["Spoken-rule compiler"]
    Proc -->|"money"| Ledger["Banking ledger"]
    Ledger --> Eval["Typed AST evaluator"]
    Eval --> Feat["Feature engine over history"]
    Comp --> Cache["Reply cache"]
    Ledger --> Cache
    Cache --> Client
```

### Component responsibilities

| Module | Role |
| --- | --- |
| [`app/main.py`](app/main.py) | HTTP routes and strict JSON parsing (`parse_float=Decimal`) |
| [`app/validation.py`](app/validation.py) | Typed projection of each event type; 400 field errors |
| [`app/session.py`](app/session.py) | Coordinator and per-session sequencer, gap timer and reply cache |
| [`app/translator.py`](app/translator.py) | Production spoken-rule compiler |
| [`app/compiler.py`](app/compiler.py) | `Compiler` interface, `compile_rules` validation, 422 boundary |
| [`app/rules.py`](app/rules.py) | AST evaluation and multi-rule aggregation |
| [`app/features.py`](app/features.py) | Closed registry of history features, built-ins and event fields |
| [`app/ledger.py`](app/ledger.py) | Balances, holds, freezes, hold capacity, verdicts |
| [`app/models.py`](app/models.py) | Frozen dataclasses for events, rules and AST nodes |

### Data flow, state ownership and trust boundaries

- **Data flow:** parse → validate → find the session → reject duplicates and stale seqs → buffer → drain in seq order → compile or decide → cache the reply → respond.
- **State ownership:** each night's buffer, ruleset, history, balances, freezes, holds and reply cache belong to one `Session`. Only that session's drain task changes them, one event at a time. Sessions share nothing.
- **Trust boundaries:** wire fields are type-checked at the edge, and booleans are never accepted as integers. Rule text and memos are data only: there is no `eval`, `exec`, template engine or model call. The runtime holds no secrets.
- **Deployment topology:** one Uvicorn process behind Railway's HTTPS edge. More workers or replicas would split session state, so there are none.

The full walkthrough is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Natural-language rule compiler

<p align="center"><img src="docs/assets/compiler-pipeline.svg" alt="Ten compiler stages from spoken English to an active ruleset, with a worked example and grounding table" width="100%"></p>

A real rule and its compiled form, from `app/translator.py` on `a721c24`:

```text
"If the customer had a SIM swap 30 minutes ago or less, and either the payee is new
 or the memo contains any of "urgent", "gift", ignoring case, decline it as an account
 takeover, freeze the account, and don't check any further rules."

all(
  f.mins_since_sim_swap  lte  30,
  any(counterparty.is_new  eq  true,
      event.memo  contains_any  ["urgent", "gift"]))
→ DECLINE · ACCOUNT_TAKEOVER · freeze · stop
```

| Spoken description | Grounded fact |
| --- | --- |
| "more than 20000 Taka in earlier transfers, MFS cash-outs, card payments or bill payments in the 30 minutes before this event" | `f.out_sum_30m gt 20000` |
| "largest card payment … 120 minutes … (and this one)" | `f.card_max_120m` (current event included) |
| "the amount is the string \"7000\"" | `event.amount eq "7000"`, which never equals the integer 7000 |
| "the customer's risk score is more than 80" | `undefined.*`, which reads as missing, so the comparison is false |

### How it works

`app/translator.py` is deterministic, local, and dependency-free. Rule text is treated as untrusted data. The compiler parses it with token scanners and fixed patterns, then grounds descriptions against a closed registry. Nothing in it is evaluated or executed.

1. **Lexical.** Double-quoted literals (straight or curly) are replaced by placeholders before any other processing. Their case, spacing, Bangla, and empty strings are kept exactly. Grammar outside quotes is NFC-normalized and lower-cased, and apostrophes and dashes are unified. Text containing the reserved placeholder brackets outside quotes is rejected.
2. **Outcome.** The decision verb, one reason phrase, the freeze phrase, and exactly one stop or continue phrase are found outside literals and removed. This works for outcome-first, outcome-last, and multi-sentence rules. If a grammar word such as "all hold:" repeats a decision verb, the verb that takes an object ("hold it") wins.
3. **Condition isolation.** Intro and outro filler such as "if", "when", "then", and "Once that matches" is stripped. A suffix scan handles trailing connectors without regex backtracking.
4. **Protection.** Parentheses, "X or more" and "or less" wording, "missing or null", age bands, value lists ("is one of", "is none of", "contains any of these, ignoring case"), the empty-list and empty-group phrases, "(and this one)", "city or district", and event-type enumerations ("transfers, MFS cash-outs, card payments or bill payments") become tokens. Conjunctions inside them can never split a condition.
5. **Grouping.** A recursive-descent parser handles "both … and …", "either … or …", "all of these:", "any one of these:", counted lists ("three things come together: …"), and "it is not the case that …". It also handles nesting and top-level and/or lists, never mixing "and" with "or" in one list.
6. **Leaves.** Each leaf separates its comparison from its fact description. The comparison covers `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains_any`, and `is_missing`, with typed values: "the number 1", "the string \"7000\"", true, false, null, large and negative integers. Filter constants inside a feature description, such as "of at least 10000 Taka each" or "of 100 Taka or less", are not taken as thresholds. The description is grounded by aggregation, event types, window, filter, field, inclusion of the current event, and group key against all 49 features. It is also checked against ordered patterns for the 8 built-ins and 36 event fields, including enum words such as "sent by RTGS", "elderly", "aged 60 or more", and "online".
7. **Unknown facts.** A recognized history measure over a window or mix the table does not define, such as failed logins over 15 minutes or outgoing count over 40 minutes, compiles to an `undefined.*` fact. So does a description nothing in the table matches, such as a "risk score". Under Rule Language §1.6 item 5 these read as missing. They are never mapped to the nearest supported window.
8. **Validation and cache.** The existing `compile_rules` validates metadata and AST before installation. Translations are cached with `lru_cache(4096)` by exact text and compiler version. Frozen AST nodes are shared and rule metadata is attached per ruleset. An enabled rule that cannot be translated fails the whole ruleset with a 422. A disabled rule that cannot be translated is installed as an inert placeholder, because disabled rules are never evaluated and never report facts.

**Failure path:** "Hold it as card testing if the transfer goes over the moon." raises `CompilationError` ("Stop flag must be said exactly once"), and the client receives 422 `COMPILATION_FAILED`. A failed update keeps the previous rules.

## Event sequencing and concurrency

<p align="center"><img src="docs/assets/event-sequencing.svg" alt="Out-of-order arrivals buffered and released in order, a gap timeout, and duplicate replay" width="100%"></p>

- **Ordering:** each session processes events strictly by `seq`. An early event waits in the pending buffer until its predecessors arrive.
- **Gap timeout:** if `next_seq` is still missing `gap_timeout_ms` after the earliest buffered arrival, the cursor jumps to the lowest buffered seq. A late arrival of the skipped seq gets 409 `STALE_SEQ`. Measured locally: with `gap_timeout_ms: 1500`, a seq 3 waiting for a seq 2 that never came was answered after **1508.4 ms**.
- **Duplicates:** a completed seq replays its cached status and body byte for byte. A buffered or in-flight seq shares the same future. A different payload under a used seq gets 409 `PAYLOAD_MISMATCH` and changes nothing.
- **Concurrency:** one drain task per session runs on one event loop, so ledger effects never interleave. The randomized P06.1 suite checks this against a sequential reference ledger: 300 concurrent operations with zero negative balances, zero double spending and zero duplicate effects.

## Decision engine

<p align="center"><img src="docs/assets/decision-engine.svg" alt="The ordered banking pipeline for a money event, with its effect on the available balance" width="100%"></p>

For every money event, in order:

1. Incoming funds are credited, even to a frozen account, and approved.
2. A frozen source gets `DECLINE` `ACCOUNT_FROZEN`.
3. An available balance below the amount gets `DECLINE` `INSUFFICIENT_FUNDS`.
4. Enabled rules run in `(priority, id)` order, and `stop` ends the scan.
5. A `HOLD` beyond the hour's `hold_capacity_per_hour` becomes `APPROVE` `HOLD_CAPACITY_EXCEEDED`.
6. A final `DECLINE` freezes the account if a matched `DECLINE` rule asks for it.
7. Effects are applied: `APPROVE` debits the source, `HOLD` reserves the amount, `DECLINE` changes nothing.

How results combine: the decision comes from the first matching rule, `reason_codes` lists every matched reason in order, and the ruleset default applies when nothing matches. The Rule Language defines no severity order between conflicting decisions, so Night Watch does not invent one.

<p align="center"><img src="docs/assets/ledger-lifecycle.svg" alt="A 15,000 Taka hold resolved by either a FRAUD or a LEGIT verdict" width="100%"></p>

An `ANALYST_VERDICT` of `FRAUD` returns the reservation and marks the payee as confirmed fraud. `LEGIT` captures the reservation and credits the internal recipient. Only the first verdict has an effect.

## Historical feature engine

[`app/features.py`](app/features.py) defines every keyword-table feature as data: aggregation, event types, window, filters, group key and whether the current event is included. Windows are inclusive: an earlier event counts when `0 ≤ now − event_time ≤ N minutes`. History holds every valid processed event, whatever its decision. The complete registry, generated from the code, is in [docs/FEATURES.md](docs/FEATURES.md).

## Technology stack

| Layer | Choice | Why |
| --- | --- | --- |
| Language | Python 3.11+ (verified on 3.11 and 3.12) | `asyncio`, `Decimal`, frozen dataclasses |
| HTTP | FastAPI 0.141.1 | Thin routing; generated docs disabled |
| Server | Uvicorn 0.52.1, `--workers 1` | One event loop owns all state |
| Compiler | Standard library only (`re`, `unicodedata`, `functools`) | Deterministic, auditable, no network |
| Tests | pytest 9.0.2, httpx 0.28.1 | ASGI and live-HTTP tests |
| Hosting | Railway | Always-on single replica with HTTPS |

## Repository structure

```text
.
├── app/
│   ├── main.py            HTTP routes, strict JSON
│   ├── validation.py      typed event projection
│   ├── models.py          events, rules, AST nodes
│   ├── session.py         coordinator, sequencer, reply cache
│   ├── compiler.py        Compiler interface, compile_rules
│   ├── translator.py      spoken-rule compiler
│   ├── features.py        feature registry and fact resolution
│   ├── rules.py           AST evaluation and aggregation
│   └── ledger.py          balances, holds, freezes, verdicts
├── tests/
│   ├── test_*.py          unit, API, production, Night 0 and regression tests
│   ├── audit/             P03 independent audit and frozen gold corpus
│   ├── release_audit/     P05 blind corpus, e2e nights, security preflight
│   └── max_score_audit/   P06.1 fresh rules and randomized suite
├── docs/
│   ├── ARCHITECTURE.md  API.md  FEATURES.md  VERIFICATION.md  DEPLOYMENT.md
│   ├── SPEC.md  STATE.md  P03…P061 phase reports
│   └── assets/            animated SVG diagrams and badges
├── requirements.txt       runtime: fastapi, uvicorn
└── requirements-dev.txt   + pytest, httpx
```

The organizer's PDFs and the Night 0 JSON are gitignored and have never been committed.

## Quick start

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt

python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
curl -fsS http://127.0.0.1:8000/health      # {"status":"ok"}
```

Run one worker and one replica. Each worker keeps its own in-memory session state, which is lost on restart.

## API

| Method | Path | Returns |
| --- | --- | --- |
| `GET` | `/health` | `{"status":"ok"}` |
| `POST` | `/decide` | A decision, an `ACK`, or an error code |

A real exchange, captured locally on `a721c24` with synthetic data. A SIM swap 10 minutes earlier, a new payee and an "Urgent gift" memo trigger `R-ATO-1`:

```json
{
  "decision": "DECLINE",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-ATO-1"],
  "actions": [{"type": "FREEZE", "account_id": "A-100"}],
  "facts": {"counterparty.is_new": true, "f.mins_since_sim_swap": 10, "f.out_count_10m": 0},
  "explanation": "DECLINE by R-ATO-1 (ACCOUNT_TAKEOVER). The account was frozen.",
  "balance_after": 80000
}
```

| HTTP | `error` | When |
| --- | --- | --- |
| 400 | `MALFORMED_JSON` | The body is not one JSON object |
| 400 | `MISSING_FIELD` · `INVALID_FIELD` · `UNKNOWN_TYPE` | Schema violations |
| 400 | `UNKNOWN_SESSION` · `UNKNOWN_ACCOUNT` | No such open session or account |
| 409 | `PAYLOAD_MISMATCH` | A seq reused with a different payload |
| 409 | `STALE_SEQ` | A seq the cursor has already passed |
| 422 | `COMPILATION_FAILED` | An enabled rule cannot be compiled |

Full request and response pairs for `SESSION_START`, the fraud `TRANSFER`, a duplicate, `RULES_UPDATE`, a frozen account, `SESSION_END`, gap expiry and every error are in [docs/API.md](docs/API.md).

## Verification

<p align="center"><img src="docs/assets/verification-dashboard.svg" alt="Verification dashboard for candidate a721c24" width="100%"></p>

```sh
python -m pytest -q
NIGHT_WATCH_AUDIT=1 NIGHT_WATCH_RELEASE_AUDIT=1 NIGHT_WATCH_MAX_SCORE=1 \
NIGHT_WATCH_REPLAY_NIGHT0=1 python -m pytest -q
```

| Evidence | Revision | Result |
| --- | --- | --- |
| Full suite, all four gates | `a721c24`, local | 612 passed, 287 subtests, 0 failed, 0 skipped |
| P03 frozen gold corpus | `a721c24`, local | 249/249 exact AST and semantic |
| P05 blind corpus | `a721c24`, local | 90/90 exact AST and semantic |
| P06.1 fresh rules | `a721c24`, local | 40/40 exact AST and semantic |
| Keyword-compliance regressions | `a721c24`, local | 18/18 (11 failed before the fix) |
| Official Night 0 replay | `a721c24`, local ASGI | Passed, all graded fields |
| Remote release checks | `8e5ea05`, Railway | 9/9, Night 0 7/7 |

These are the project's own tests, not official grader scores. The Night 0 replay needs the organizer's JSON locally. Commands, gates, per-revision history and the earlier phase notes are in [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Performance

Each number names where it was measured. Local and hosted numbers are not comparable.

| Measurement | Revision and environment | Value |
| --- | --- | --- |
| Rule compile, cold, per rule | P02, local | median 0.21 ms, p95 0.55 ms |
| 30-rule ruleset, cold | P02, local | 8.7 ms |
| Rule evaluation over 500 history events | P02, local | 0.77 ms |
| Worst adversarial compile (308 texts, up to 20,000 chars) | P02, local | 53 ms |
| `SESSION_START` with first compile | `a721c24`, local Uvicorn over loopback | 47.9 ms |
| Ordinary `/decide` round trip | `a721c24`, local Uvicorn over loopback | 4–8 ms |
| `/decide` round trip, client in Bangladesh | `8e5ea05`, Railway over HTTPS | median 281 ms, p95 421 ms |
| Gap expiry wait (`gap_timeout_ms` 1500) | `8e5ea05`, Railway | 1775 ms observed (by design) |

## Security and reliability

- **No code execution from input.** Rules and memos are parsed by fixed scanners; there is no `eval` or `exec`, and quoted text stays literal. The security suites passed 30/30 in the P06.1 report: inert quoted prompt injection, bounded pathological inputs, malformed JSON, no network calls, no tracked secrets.
- **Strict input.** Duplicate and conflicting payloads, stale seqs, wrong JSON types, `NaN`/`Infinity` and booleans in place of integers are all refused with explicit codes.
- **Exactly-once effects.** Replies are cached per seq, and holds are removed on their first verdict.
- **No secrets.** The runtime needs no keys or credentials, and Git history contains none.
- **DAST result.** A local HawkScan of candidate `c0c4398` (StackHawk scan `d261d0b5`) reported **one Low finding**: `X-Content-Type-Options` is missing on `GET /health`. It passed the scan threshold and is not fixed. The final candidate `a721c24` has not been scanned.

## Deployment

```sh
python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```

Railway runs commit **`8e5ea05`** (source identical to `b833a34`) with one replica, sleeping off and `/health` as the health check. The final candidate **`a721c24` is verified locally but not deployed.** Operating rules, rollback and the current state are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Limitations

- The parser covers the conventions of Rule Language §1.7 and the paraphrases we tested. It cannot guarantee every hidden wording. A phrase it cannot structure fails the ruleset with a 422 rather than guessing. Pronoun-only references such as "it happened 30 minutes ago", with no event named, are not resolved.
- A description that matches no keyword at all becomes an `undefined.*` fact that reads as missing, per the rule language. If the description actually meant a supported fact in wording the registry lacks, that leaf is wrong, but the rest of the ruleset still applies.
- `undefined.*` facts are not listed in `facts`, which follows P01's output policy for recognized keywords only.
- If a feature description says nothing about the current event, the parser assumes it is excluded. Features that include the current event require that inclusion to be stated. Explicit grouping keys and inclusion must agree with the feature definition.
- If text falls into two condition fragments on either side of the outcome, the fragments are combined with `all`.
- State lives in one process. A restart loses open sessions, and the service cannot scale out.
- No LLM fallback exists, because no authorized runtime provider credentials exist.

## Team and AI disclosure

**Repository collaborators:** [@A-K-M-Asifuzzaman](https://github.com/A-K-M-Asifuzzaman), [@Efti-Hasan](https://github.com/Efti-Hasan), [@mdjameee400](https://github.com/mdjameee400), [@RoBiul-Hasan-Jisan](https://github.com/RoBiul-Hasan-Jisan).

**AI tools used:**

- **OpenAI Codex:** P01, P04 and P05.1 specification analysis, implementation and tests.
- **Claude Code (Anthropic):** the P02 spoken-rule compiler and its tests, the P06.2 to final keyword-compliance compiler fixes, release verification and deployment checks, and this documentation and its diagrams.
- **Google Gemini / Antigravity:** development assistance.
- **ChatGPT (OpenAI):** phase planning and orchestration of the work briefs.

Gold and held-out ASTs were written by hand from the keyword table, not generated by the compiler. Night Watch makes no model calls at runtime.

<p align="center"><img src="docs/assets/footer.svg" alt="Night Watch: built for correctness, engineered for reliability" width="100%"></p>
