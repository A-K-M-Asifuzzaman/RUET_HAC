# Night Watch HTTP API

Two endpoints. Every example below is a real request and response captured on December 10, 2026 from a local single-worker Uvicorn running candidate commit `a721c24`, using synthetic accounts and rules written for this document. None of it comes from the official grader or the protected competition files.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness. Returns `{"status":"ok"}` with HTTP 200. |
| `POST` | `/decide` | Accepts one JSON event and returns its decision, acknowledgment or error. |

FastAPI's generated `/docs`, `/redoc` and `/openapi.json` routes are disabled.

## Conventions

- Bodies are parsed with `json.loads(..., parse_float=Decimal)`. A non-object body, invalid UTF-8, `NaN` or `Infinity`, or deeply nested input is rejected as `MALFORMED_JSON`.
- `seq` orders events within one `session_id`. The service applies events strictly in `seq` order, whatever order they arrive in (see [Sequencing](#sequencing-and-replay)).
- Money is integer Taka. `balance_after` is the source account's available balance after the event.
- Non-money events (`SESSION_START`, `SESSION_END`, `RULES_UPDATE`, `SIM_SWAP`, `ANALYST_VERDICT` and other signals) answer `ACK`.

## GET /health

```sh
curl -fsS http://127.0.0.1:8000/health
```

```json
{"status": "ok"}
```

## POST /decide

```sh
curl -sS -X POST http://127.0.0.1:8000/decide \
  -H 'content-type: application/json' \
  --data @event.json
```

### 1. SESSION_START

Opens a night: accounts, hold capacity, gap timeout and the initial ruleset. Every enabled rule is compiled before the session opens. The first compile of a process includes regex warm-up (47.9 ms here).

**Request**

```json
{
  "session_id": "demo-night",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-11T01:00:00+06:00",
  "received_at": "2026-12-11T01:00:00+06:00",
  "config": {
    "night_start": "2026-12-11T01:00:00+06:00",
    "night_end": "2026-12-11T06:00:00+06:00",
    "hold_capacity_per_hour": 2,
    "gap_timeout_ms": 1500,
    "accounts": [
      {
        "account_id": "A-100",
        "customer_id": "C-1",
        "balance": 80000
      },
      {
        "account_id": "A-200",
        "customer_id": "C-2",
        "balance": 0
      }
    ],
    "rules": {
      "version": "night-1",
      "default": {
        "decision": "APPROVE",
        "reason": "NONE"
      },
      "rules": [
        {
          "id": "R-ATO-1",
          "priority": 10,
          "enabled": true,
          "text": "If the customer had a SIM swap 30 minutes ago or less, and either the payee is new or the memo contains any of \"urgent\", \"gift\", ignoring case, decline it as an account takeover, freeze the account, and don't check any further rules."
        },
        {
          "id": "R-MULE-1",
          "priority": 20,
          "enabled": true,
          "text": "If this account made 3 or more transfers, MFS cash-outs, card payments or bill payments in the 10 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest."
        }
      ]
    }
  }
}
```

**Response** · HTTP 200

```json
{
  "decision": "ACK",
  "reason_codes": [
    "NONE"
  ],
  "matched_rules": [],
  "actions": []
}
```

`R-ATO-1` compiles to this typed AST:

```text
all(
  f.mins_since_sim_swap  lte  30,
  any(counterparty.is_new  eq  true,
      event.memo  contains_any  ["urgent", "gift"]))
→ DECLINE · ACCOUNT_TAKEOVER · freeze · stop
```

### 2. A fraud TRANSFER

A `SIM_SWAP` signal (seq 2, answered `ACK`) came 10 minutes earlier. The payee has no `first_seen`, so it is new, and the memo contains "Urgent". `R-ATO-1` matches, the transfer is declined, the account is frozen and `stop` ends the scan. `facts` lists every fact referenced by the enabled rules.

**Request**

```json
{
  "session_id": "demo-night",
  "seq": 3,
  "type": "TRANSFER",
  "ts": "2026-12-11T01:15:00+06:00",
  "received_at": "2026-12-11T01:15:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 412,
    "last_active_days": 1,
    "avg_monthly_out": 60000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-100",
  "amount": 15000,
  "rail": "NPSB",
  "device_id": "D-7",
  "geo": "Dhaka",
  "memo": "Urgent gift for you",
  "counterparty": {
    "account_id": "P-9",
    "bank": "Example Bank",
    "name": "Payee",
    "first_seen": null
  }
}
```

**Response** · HTTP 200

```json
{
  "decision": "DECLINE",
  "reason_codes": [
    "ACCOUNT_TAKEOVER"
  ],
  "matched_rules": [
    "R-ATO-1"
  ],
  "actions": [
    {
      "type": "FREEZE",
      "account_id": "A-100"
    }
  ],
  "facts": {
    "counterparty.is_new": true,
    "f.mins_since_sim_swap": 10,
    "f.out_count_10m": 0
  },
  "explanation": "DECLINE by R-ATO-1 (ACCOUNT_TAKEOVER). The account was frozen.",
  "balance_after": 80000
}
```

### 3. Duplicate delivery

The identical seq 3 payload is answered from the reply cache with the same status and body, byte for byte. No ledger effect is applied twice.

**Request** · identical to example 2

```json
{
  "session_id": "demo-night",
  "seq": 3,
  "type": "TRANSFER",
  "ts": "2026-12-11T01:15:00+06:00",
  "received_at": "2026-12-11T01:15:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 412,
    "last_active_days": 1,
    "avg_monthly_out": 60000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-100",
  "amount": 15000,
  "rail": "NPSB",
  "device_id": "D-7",
  "geo": "Dhaka",
  "memo": "Urgent gift for you",
  "counterparty": {
    "account_id": "P-9",
    "bank": "Example Bank",
    "name": "Payee",
    "first_seen": null
  }
}
```

**Response** · HTTP 200

```json
{
  "decision": "DECLINE",
  "reason_codes": [
    "ACCOUNT_TAKEOVER"
  ],
  "matched_rules": [
    "R-ATO-1"
  ],
  "actions": [
    {
      "type": "FREEZE",
      "account_id": "A-100"
    }
  ],
  "facts": {
    "counterparty.is_new": true,
    "f.mins_since_sim_swap": 10,
    "f.out_count_10m": 0
  },
  "explanation": "DECLINE by R-ATO-1 (ACCOUNT_TAKEOVER). The account was frozen.",
  "balance_after": 80000
}
```

A seq 3 with a different payload (amount 14000 instead of 15000) is refused and changes nothing:

```json
{"error": "PAYLOAD_MISMATCH"}
```

(HTTP 409.)

### 4. RULES_UPDATE

Replaces the active ruleset from this seq onward. History, balances, freezes and holds are kept. If any enabled rule fails to compile, the reply is 422 `COMPILATION_FAILED` and the previous rules stay active.

**Request**

```json
{
  "session_id": "demo-night",
  "seq": 4,
  "type": "RULES_UPDATE",
  "ts": "2026-12-11T01:20:00+06:00",
  "received_at": "2026-12-11T01:20:00+06:00",
  "rules": {
    "version": "night-1b",
    "default": {
      "decision": "APPROVE",
      "reason": "NONE"
    },
    "rules": [
      {
        "id": "R-HOLD-1",
        "priority": 1,
        "enabled": true,
        "text": "If the amount is at least 10000 Taka, hold it for the analysts as mule activity, and keep checking the rest."
      }
    ]
  }
}
```

**Response** · HTTP 200

```json
{
  "decision": "ACK",
  "reason_codes": [
    "NONE"
  ],
  "matched_rules": [],
  "actions": []
}
```

### 5. A transfer from the frozen account

The freeze from example 2 lasts until the night ends. Outgoing money is declined before any rule runs.

**Request**

```json
{
  "session_id": "demo-night",
  "seq": 5,
  "type": "TRANSFER",
  "ts": "2026-12-11T01:21:00+06:00",
  "received_at": "2026-12-11T01:21:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 412,
    "last_active_days": 1,
    "avg_monthly_out": 60000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-100",
  "amount": 500,
  "rail": "NPSB",
  "device_id": "D-7",
  "geo": "Dhaka",
  "memo": null,
  "counterparty": {
    "account_id": "P-9",
    "bank": "Example Bank",
    "name": "Payee",
    "first_seen": null
  }
}
```

**Response** · HTTP 200

```json
{
  "decision": "DECLINE",
  "reason_codes": [
    "ACCOUNT_FROZEN"
  ],
  "matched_rules": [],
  "actions": [],
  "explanation": "The source account is frozen.",
  "balance_after": 80000
}
```

### 6. SESSION_END

**Request**

```json
{
  "session_id": "demo-night",
  "seq": 6,
  "type": "SESSION_END",
  "ts": "2026-12-11T01:30:00+06:00",
  "received_at": "2026-12-11T01:30:00+06:00"
}
```

**Response** · HTTP 200

```json
{
  "decision": "ACK",
  "reason_codes": [
    "NONE"
  ],
  "matched_rules": [],
  "actions": []
}
```

After `SESSION_END`, new events for that `session_id` get 400 `UNKNOWN_SESSION`; duplicates of already processed seqs still replay.

## Sequencing and replay

A session `gap-night` received seq 3 while seq 2 never arrived. With `gap_timeout_ms: 1500`, seq 3 waited in the pending buffer, then the gap expired and it was processed. The client saw the reply after **1508.4 ms**:

**Request**

```json
{
  "session_id": "gap-night",
  "seq": 3,
  "type": "TRANSFER",
  "ts": "2026-12-11T01:02:00+06:00",
  "received_at": "2026-12-11T01:02:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 412,
    "last_active_days": 1,
    "avg_monthly_out": 60000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-100",
  "amount": 1000,
  "rail": "NPSB",
  "device_id": "D-7",
  "geo": "Dhaka",
  "memo": null,
  "counterparty": {
    "account_id": "P-9",
    "bank": "Example Bank",
    "name": "Payee",
    "first_seen": null
  }
}
```

**Response** · HTTP 200

```json
{
  "decision": "APPROVE",
  "reason_codes": [
    "NONE"
  ],
  "matched_rules": [],
  "actions": [],
  "facts": {},
  "explanation": "APPROVE by the ruleset default (NONE).",
  "balance_after": 79000
}
```

A late seq 2 is then refused, because the cursor has moved past it:

```json
{"error": "STALE_SEQ"}
```

(HTTP 409.)

| Situation | Result |
| --- | --- |
| Seq already processed, same payload | Cached status and body, replayed verbatim |
| Seq already processed, different payload | 409 `PAYLOAD_MISMATCH` |
| Seq buffered or in flight, same payload | Waits on the same future and shares its reply |
| Seq buffered or in flight, different payload | 409 `PAYLOAD_MISMATCH` |
| Seq below the cursor, never processed | 409 `STALE_SEQ` |
| Gap not filled within `gap_timeout_ms` of the earliest buffered arrival | Cursor jumps to the lowest buffered seq |

## Error reference

| HTTP | `error` | Raised when |
| --- | --- | --- |
| 400 | `MALFORMED_JSON` | The body is not one JSON object, is not UTF-8, or contains `NaN`/`Infinity` |
| 400 | `MISSING_FIELD` | A required field for the event type is absent |
| 400 | `INVALID_FIELD` | A field has the wrong JSON type or an out-of-range value |
| 400 | `UNKNOWN_TYPE` | `type` is not a supported event type |
| 400 | `UNKNOWN_SESSION` | No open session has this `session_id`, or it has ended |
| 400 | `UNKNOWN_ACCOUNT` | The event names an account the session does not hold |
| 409 | `PAYLOAD_MISMATCH` | A seq is reused with a different payload |
| 409 | `STALE_SEQ` | A seq arrives after the cursor has passed it |
| 422 | `COMPILATION_FAILED` | An enabled rule in `SESSION_START` or `RULES_UPDATE` cannot be compiled |

Captured error responses:

#### 400 MALFORMED_JSON

**Request**

```text
{not json
```

**Response** · HTTP 400

```json
{
  "error": "MALFORMED_JSON"
}
```

#### 400 MISSING_FIELD · `amount` removed

**Request**

```json
{
  "session_id": "demo-night",
  "seq": 7,
  "type": "TRANSFER",
  "ts": "2026-12-11T01:31:00+06:00",
  "received_at": "2026-12-11T01:31:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 412,
    "last_active_days": 1,
    "avg_monthly_out": 60000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-100",
  "rail": "NPSB",
  "device_id": "D-7",
  "geo": "Dhaka",
  "memo": null,
  "counterparty": {
    "account_id": "P-9",
    "bank": "Example Bank",
    "name": "Payee",
    "first_seen": null
  }
}
```

**Response** · HTTP 400

```json
{
  "error": "MISSING_FIELD"
}
```

#### 400 UNKNOWN_SESSION

**Request**

```json
{
  "session_id": "no-such-night",
  "seq": 2,
  "type": "TRANSFER",
  "ts": "2026-12-11T01:01:00+06:00",
  "received_at": "2026-12-11T01:01:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 412,
    "last_active_days": 1,
    "avg_monthly_out": 60000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-100",
  "amount": 10,
  "rail": "NPSB",
  "device_id": "D-7",
  "geo": "Dhaka",
  "memo": null,
  "counterparty": {
    "account_id": "P-9",
    "bank": "Example Bank",
    "name": "Payee",
    "first_seen": null
  }
}
```

**Response** · HTTP 400

```json
{
  "error": "UNKNOWN_SESSION"
}
```

#### 422 COMPILATION_FAILED

**Request**

```json
{
  "session_id": "bad-rules",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-11T01:00:00+06:00",
  "received_at": "2026-12-11T01:00:00+06:00",
  "config": {
    "night_start": "2026-12-11T01:00:00+06:00",
    "night_end": "2026-12-11T06:00:00+06:00",
    "hold_capacity_per_hour": 2,
    "gap_timeout_ms": 1500,
    "accounts": [
      {
        "account_id": "A-100",
        "customer_id": "C-1",
        "balance": 80000
      },
      {
        "account_id": "A-200",
        "customer_id": "C-2",
        "balance": 0
      }
    ],
    "rules": {
      "version": "night-1",
      "default": {
        "decision": "APPROVE",
        "reason": "NONE"
      },
      "rules": [
        {
          "id": "R-X",
          "priority": 1,
          "enabled": true,
          "text": "Hold it as card testing if the transfer goes over the moon."
        }
      ]
    }
  }
}
```

**Response** · HTTP 422

```json
{
  "error": "COMPILATION_FAILED"
}
```

The compiler's message for the 422 above is "Stop flag must be said exactly once". The client sees only the error code. A failed `SESSION_START` still opens the session with the ruleset default, and a failed `RULES_UPDATE` keeps the previous rules. Either way the event is recorded in history and its 422 is cached for replays of that seq.

## Hold verdicts

Two separate sessions, each starting at 80,000 Taka, held a 15,000 Taka transfer to the internal account A-200 and then received opposite verdicts. A later 1,000 Taka transfer reports the source balance:

| Branch | After the hold | After the verdict | After a later 1,000 transfer |
| --- | --- | --- | --- |
| `ANALYST_VERDICT` `FRAUD` | 65,000 | 80,000 (reservation released) | 79,000 |
| `ANALYST_VERDICT` `LEGIT` | 65,000 | 65,000 (captured, A-200 credited) | 64,000 |

Repeating a verdict for the same `ref_seq` answers `ACK` with no further effect.
