# Night Watch architecture

Night Watch is a single asyncio process that keeps one state machine for each night (`session_id`). It has no database, queue, cache server or external API. This document describes the source at candidate commit `a721c24`.

<p align="center"><img src="assets/system-architecture.svg" alt="Night Watch system architecture" width="100%"></p>

## Components

| Module | Responsibility |
| --- | --- |
| `app/main.py` | FastAPI app. `GET /health`, `POST /decide`. Strict JSON parsing (`parse_float=Decimal`, no `NaN`/`Infinity`), 400 `MALFORMED_JSON`. Wires the production compiler by default. |
| `app/validation.py` | Projects the wire payload onto typed event dataclasses per event type. Emits `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`. |
| `app/models.py` | Frozen dataclasses for events, rules and AST nodes. |
| `app/session.py` | `Coordinator` maps `session_id` to `Session`. Each `Session` owns its pending buffer, completed-reply cache, `next_seq` cursor, drain task and gap timer. |
| `app/compiler.py` | The `Compiler` interface, `compile_rules` validation and the `COMPILATION_FAILED` boundary. |
| `app/translator.py` | The production spoken-rule compiler: deterministic, local, no model and no network. |
| `app/features.py` | The closed registry: 49 history features, 8 built-in facts (4 account and transaction built-ins plus 4 payee facts) and 36 event fields, with their window semantics. |
| `app/rules.py` | Evaluates typed AST nodes and aggregates rule outcomes. |
| `app/ledger.py` | Balances, holds, freezes, hourly hold capacity, verdicts and confirmed-fraud payees. |

## Request data flow

```mermaid
flowchart TD
    C["HTTP client"] --> M["main.py: strict JSON"]
    M -->|"400 MALFORMED_JSON"| C
    M --> V["validation.py: typed event"]
    V -->|"400 field errors"| C
    V --> K["Coordinator: session lookup"]
    K -->|"400 UNKNOWN_SESSION"| C
    K --> S["Session: duplicate and seq checks"]
    S -->|"cached reply or 409"| C
    S --> P["Pending buffer"]
    P -->|"drain strictly by seq, or gap timeout"| X["process event"]
    X --> R{"rules event?"}
    R -->|"yes"| T["translator + compile_rules"]
    T -->|"422 COMPILATION_FAILED"| H
    T --> H["history + ACK"]
    R -->|"no"| L["ledger pipeline"]
    L --> E["rules.py: evaluate AST over features"]
    E --> L
    L --> H2["effects, history, reply cache"]
    H --> Z["cached reply"]
    H2 --> Z
    Z --> C
```

1. `main.py` parses the body. Anything other than one JSON object gets 400.
2. `validation.py` builds a typed event or raises a 400 error code.
3. `Coordinator.submit` finds the session. A `SESSION_START` creates it.
4. `Session.submit` checks the reply cache and the pending buffer for duplicates, refuses stale seqs and unknown accounts, then buffers the event with a future.
5. The drain task processes buffered events strictly in `seq` order. When `next_seq` is missing, a timer fires at the earliest buffered arrival plus `gap_timeout_ms` and the cursor jumps to the lowest buffered seq.
6. Rule events compile through the `Compiler`. Money events run the ledger pipeline, which calls the rule evaluator.
7. The reply is stored with its payload in the completed cache, and the future resolves for every waiting duplicate.

## Decision pipeline

<p align="center"><img src="assets/decision-engine.svg" alt="Night Watch decision engine" width="100%"></p>

For each money event, in order (`app/ledger.py`):

1. **Incoming funds** (`SALARY_CREDIT`, `REMITTANCE_IN`) are credited, even to a frozen account, and answered `APPROVE` with no rule evaluation.
2. **Frozen source:** `DECLINE` `ACCOUNT_FROZEN`.
3. **Available balance below the amount:** `DECLINE` `INSUFFICIENT_FUNDS`. Held funds are not available.
4. **Rules:** enabled rules run in `(priority, id)` order. `stop` ends the scan.
5. **Hold capacity:** if the result is `HOLD` and the civil hour, keyed by `(date, hour)`, has used its `hold_capacity_per_hour`, the decision becomes `APPROVE` with `HOLD_CAPACITY_EXCEEDED`.
6. **Freeze:** if the final decision is `DECLINE` and a matched `DECLINE` rule asks for it, the account is frozen until the night ends and `FREEZE` is reported in `actions`.
7. **Effects:** `APPROVE` debits the source and credits an `INTERNAL` recipient. `HOLD` debits into a reservation. `DECLINE` changes nothing.

### Aggregation as implemented

- The decision is the first matching rule's decision.
- `reason_codes` lists the reason of every matched rule, in evaluation order.
- With no match, the ruleset default applies.
- `facts` holds the values of every recognized fact referenced by an enabled rule.

The Rule Language does not define a severity order for conflicting decisions, and Night Watch does not invent one.

## Ledger lifecycle

<p align="center"><img src="assets/ledger-lifecycle.svg" alt="Night Watch ledger lifecycle" width="100%"></p>

An `ANALYST_VERDICT` resolves the hold created by `ref_seq`:

- **FRAUD:** the reservation returns to the source, and the payee of the referenced transfer is recorded as confirmed fraud. Later rules read this as `counterparty.confirmed_fraud`.
- **LEGIT:** the reservation is captured, and an `INTERNAL` destination is credited.

The hold is removed on its first verdict, so repeated verdicts are acknowledged with no effect.

## Historical feature engine

`app/features.py` defines every history feature as data: aggregation (count, sum, max, distinct, minutes-since), event types, window, filters, group key and whether the current event is included. Windows are inclusive: an earlier event counts when `0 ≤ now − event_time ≤ N minutes`. History contains every valid processed event, whatever its decision. The full registry, generated from the code, is in [FEATURES.md](FEATURES.md).

Unknown descriptions compile to `undefined.*` facts, which read as missing under Rule Language §1.6 item 5. They are never mapped to the nearest supported window.

## Compiler

<p align="center"><img src="assets/compiler-pipeline.svg" alt="Night Watch compiler pipeline" width="100%"></p>

`app/translator.py` treats rule text as untrusted data. Nothing in it is evaluated or executed.

1. **Lexing:** double-quoted literals, straight or curly, are masked before anything else, so their case, spacing, Bangla and empty strings survive exactly.
2. **Normalization:** grammar outside quotes is NFC-normalized and lower-cased, and apostrophes and dashes are unified.
3. **Outcome extraction:** the decision verb, the reason, the freeze phrase and exactly one stop or continue phrase are found and removed.
4. **Protection:** parentheses, "or more" and "or less", value lists, age bands, "(and this one)" and event-type enumerations become tokens, so their conjunctions never split a condition.
5. **Parsing:** recursive descent over "all of these", "any one of these", "both … and", "either … or", "it is not the case that" and plain and/or lists.
6. **Grounding:** each leaf's description is matched against the closed registry by aggregation, event types, window, filter, inclusion and group key.
7. **Validation:** `compile_rules` checks operators, value types and metadata.
8. **Caching:** `lru_cache(4096)` keyed by exact text and `COMPILER_VERSION`.

An enabled rule that cannot be compiled fails the whole ruleset with 422.

## State ownership

All mutable state belongs to a `Session` and is touched only by that session's drain task, one event at a time. Sessions share no state. The `Coordinator` dictionary maps ids to sessions and nothing else.

| State | Owner | Lifetime |
| --- | --- | --- |
| Pending buffer, `next_seq`, gap timer | `Session` | Until drained |
| Completed reply cache | `Session` | Whole process |
| Active ruleset | `Session` | Until the next successful `RULES_UPDATE` |
| Processed history, confirmed-fraud payees | `Session` | Whole night |
| Balances, freezes, hold reservations, hourly hold counter | `Session.ledger` | Whole night |
| Compiled-rule cache | `translator` module | Whole process, keyed by text and version |

## Trust boundaries

- **Wire input:** every field is type-checked at `validation.py`. Booleans are not accepted as integers, and unknown event types are refused.
- **Rule text:** parsed only by fixed token scanners and patterns. There is no `eval`, `exec`, template engine or model call. Quoted literals stay literals, so prompt-injection text inside a memo or rule is inert.
- **Secrets:** there are none. The runtime needs no keys, tokens or network access.

## Deployment topology

One Uvicorn worker, one replica, with state in memory. Railway terminates HTTPS and forwards to `$PORT`. A restart or a second replica would lose or split session state, so neither is used during evaluation. See [DEPLOYMENT.md](DEPLOYMENT.md).
