# Night Watch P01 specification

Sources are the local Night Watch Problem Statement, 17 pages, Rule Language, 16 pages, and Night 0 delivery manifest. Sections below refer to those documents. The workspace contained no Participant Guidelines file.

## HTTP and request contract

`GET /health` returns HTTP 200 with `{"status":"ok"}`. `POST /decide` accepts one JSON object with string `session_id`, positive integer `seq`, string `type`, and timestamps `ts` and `received_at`. Timestamps are whole seconds in `YYYY-MM-DDTHH:MM:SS+06:00` format. Business time comes from `ts`.

All listed fields are required except `memo`, which may be absent or null. The `first_seen` key is required and nullable. Unknown fields are ignored in business logic and retained for duplicate comparison. JSON booleans never satisfy integer fields.

| Event type | Fields beyond the envelope |
| --- | --- |
| SESSION_START | `config` |
| SESSION_END | None |
| RULES_UPDATE | `rules` |
| ANALYST_VERDICT | Integer `ref_seq`, `verdict` of FRAUD or LEGIT |
| BENEFICIARY_ADD | `customer`, `beneficiary` |
| BILL_PAY | `customer`, `account_id`, `amount`, `biller_category` |
| CARD_TXN | `customer`, `account_id`, `amount`, `card_id`, `merchant`, `entry_mode` of ONLINE or POS |
| DEVICE_CHANGE | `customer`, `old_device_id`, `new_device_id` |
| LOGIN | `customer`, `device_id`, `geo`, boolean `success` |
| MFS_CASHOUT | `customer`, `account_id`, `amount`, `agent_id`, `geo`, optional `memo` |
| PASSWORD_RESET | `customer`, `device_id`, `method` |
| REMITTANCE_IN | `customer`, `account_id`, `amount`, `source_country` |
| SALARY_CREDIT | `customer`, `account_id`, `amount`, `source` |
| SIM_SWAP | `customer` |
| TRANSFER | `customer`, `account_id`, `amount`, `rail` of NPSB, BEFTN, RTGS or INTERNAL, `device_id`, `geo`, `counterparty`, optional `memo` |

Each money `amount` is a positive integer in whole Taka. Remaining scalar fields in the event table are strings. A `customer` has string `id` and `home_geo`, integer `account_age_days`, `last_active_days`, and `avg_monthly_out`, a `segment` from STUDENT, SALARIED, BUSINESS, ELDERLY, EXPAT_FAMILY, GENERAL, and an `age_band` from 18-25, 26-35, 36-45, 46-59, 60+. Both payee blocks have string `account_id`, `bank`, and `name`. The counterparty also has `first_seen` in `YYYY-MM-DD` format or null. The merchant block has string `id`, `category`, and `country`.

Session config contains timestamps `night_start` and `night_end`, integers `hold_capacity_per_hour` and `gap_timeout_ms`, an `accounts` array of string `account_id`, string `customer_id`, integer `balance` objects, and the initial `rules`. A ruleset has string `version`, `default` with decision and reason, and a `rules` array. Each spoken rule has string `id` and `text`, integer `priority`, and boolean `enabled`. An update replaces the full ruleset on successful compilation.

## Responses

HTTP 200 always carries string `decision`, ordered `reason_codes` and `matched_rules` arrays, and an `actions` array. The plain ACK is `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`. Money responses use APPROVE, HOLD or DECLINE, include integer `balance_after` and string `explanation`. Explanation is ungraded. Actions are empty or a single `{"type":"FREEZE","account_id":"..."}`. Only responses reaching rule evaluation require `facts`. Return every recognized built-in or feature referenced by any enabled rule, with null for missing facts, even across skipped branches and stop matches. Event fields stay out of the facts response.

Rule reasons are ACCOUNT_TAKEOVER, MULE_ACTIVITY, SOCIAL_ENGINEERING_SCAM, CARD_TESTING, DORMANT_REACTIVATION and NONE. Pipeline reasons are ACCOUNT_FROZEN, INSUFFICIENT_FUNDS and HOLD_CAPACITY_EXCEEDED.

| HTTP | Body `error` | Trigger |
| --- | --- | --- |
| 400 | MALFORMED_JSON | Invalid JSON or top-level value other than an object |
| 400 | MISSING_FIELD | Required field absent or null, with the nullable exception above |
| 400 | INVALID_FIELD | Wrong type, invalid enum or impossible field value |
| 400 | UNKNOWN_TYPE | String event type outside the table |
| 400 | UNKNOWN_SESSION | No session start for this session ID |
| 400 | UNKNOWN_ACCOUNT | Unknown source money account or unknown INTERNAL destination |
| 409 | PAYLOAD_MISMATCH | A known sequence arrives with a different payload |
| 409 | STALE_SEQ | An unseen sequence has already been skipped |
| 422 | COMPILATION_FAILED | Valid start or update fails compilation |

Error responses contain only `{"error":"CODE"}`. Invalid events have no effect on state, sequence, or replay. Compilation failure consumes its sequence and caches the 422. A failed start retains the config, balances, and supplied default with zero active rules. A failed update keeps the previous ruleset. Successful compilation ACKs.

## Session sequencing and banking

Each session starts at sequence 1 and ends with SESSION_END at sequence N. The official delivery waits for the opening reply before sending other events. Events process in ascending sequence. Later deliveries wait for a gap to fill or expire using the monotonic clock and the configured timeout, which is 1500 ms in official nights. A completed duplicate replays the original HTTP status and body, including after SESSION_END. An in-flight duplicate shares the same result. The grader allows 8 seconds per request, 90 seconds for health readiness, and delivers bursts of about 30 and out-of-order staggers up to 100 ms.

1. Credit salary and remittance immediately, including to frozen accounts. Reply APPROVE and NONE without rule evaluation.
2. Decline outgoing events from a frozen account with ACCOUNT_FROZEN.
3. Decline when available funds are less than the outgoing amount with INSUFFICIENT_FUNDS.
4. Evaluate the enabled rules against the current event and prior valid processed history.
5. If an hourly HOLD limit is exhausted, approve with HOLD_CAPACITY_EXCEEDED and preserve matched IDs and facts. The local civil hour includes the date. Resolved holds still count toward hourly capacity.
6. Freeze if the final decision is DECLINE and a matched DECLINE rule requests freeze. The freeze lasts to night end.
7. APPROVE debits available funds and immediately credits an internal recipient. HOLD reserves funds and delays internal credit. DECLINE leaves balances alone. Store the result and add the event to history.

A LEGIT verdict captures an open hold without a second debit and credits an internal recipient. A FRAUD verdict releases the open hold to the source and independently marks the payee of a processed transfer as confirmed fraud. Unprocessed or future references have no effect. Repeated verdicts cannot resolve a hold twice.

## Conditions and keyword registry

Enabled rules evaluate by ascending integer priority, then ascending case-sensitive Unicode rule ID. Matching rules contribute IDs and reasons until the first matching stop. Defaults apply when no rule matches. `all` and `any` have true and false identities respectively for empty child arrays. `not` negates a complete child condition.

Operators are `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, `contains_any` and `is_missing`. Missing and null yield false except for `is_missing`. Type mismatch yields false, including for `neq` and incompatible `not_in` operands. Array membership checks use strict per-element equality. Numeric relations use whole numbers. Equality is case-sensitive and exact. Substring matching applies Unicode NFC then lower-casing to both operands. An empty needle matches any string, including an empty string. An empty membership list gives false for `in` and true for `not_in` on compatible present facts. An empty substring list gives false.

The 36 `event.` paths are `type`, `amount`, `account_id`, `customer.id`, `customer.segment`, `customer.age_band`, `customer.account_age_days`, `customer.last_active_days`, `customer.avg_monthly_out`, `customer.home_geo`, `geo`, `device_id`, `rail`, `memo`, `counterparty.account_id`, `counterparty.bank`, `counterparty.name`, `counterparty.first_seen`, `agent_id`, `card_id`, `merchant.id`, `merchant.category`, `merchant.country`, `entry_mode`, `biller_category`, `source`, `source_country`, `success`, `old_device_id`, `new_device_id`, `method`, `beneficiary.account_id`, `beneficiary.bank`, `beneficiary.name`, `ref_seq` and `verdict`. Undefined names and unavailable paths read as missing.

| Built-in fact | Value |
| --- | --- |
| `account.balance` | Available source balance before the outgoing event |
| `txn.hour` | Dhaka civil hour of the outgoing event |
| `txn.geo_is_home` | Exact match of geo and home_geo on an outgoing event with geo |
| `txn.amount_pct_of_monthly_avg` | Floor of amount × 100 / max(1, avg_monthly_out) for an outgoing event |
| `counterparty.is_new` | TRANSFER first_seen is null |
| `counterparty.first_seen_days` | On TRANSFER, Dhaka calendar days since first_seen when present |
| `counterparty.confirmed_fraud` | TRANSFER payee has been confirmed fraudulent |
| `counterparty.mins_since_beneficiary_add` | On TRANSFER, full minutes since this customer's latest add of the same payee |

The 49 concrete `f.` features are listed below. Group keys are account, card, customer, device or payee ID. A missing current grouping key makes the feature missing. Earlier means every valid processed event in sequence, including declines, holds, and events before updates. Time windows include both endpoints. The current event is included only where explicitly listed and eligible. Counts, distinct counts and sums default to zero with a present grouping key. Maxima, latest fields and elapsed time default to missing. A missing field on the latest matching event remains missing. Sums skip absent amounts and elapsed minutes are floored.

| Feature suffix | Group | Computation |
| --- | --- | --- |
| `agents_90m` | Account | Distinct MFS agents over 90m, current included |
| `bills_20m` | Account | Bill payment count over 20m |
| `card_cnt_5m`, `card_count_10m`, `card_txn_15m`, `card_30m` | Card | Card payment counts over 5, 10, 15 and 30m |
| `card_max_30m`, `card_max_120m` | Card | Maximum card payment over 30 or 120m, current included only for 120m |
| `cash_count_60m` | Customer | MFS cash-out count over 60m |
| `cash_max_45m`, `cashouts_10m` | Account | Maximum MFS amount over 45m and cash-out count over 10m |
| `cp_senders_30m`, `senders_15m`, `senders_to_cp_60m`, `payers_60m` | Payee | Distinct transfer sending accounts over 30, 15, 60 and 60m. Current included for the first three |
| `cust_amt_60m` | Customer | Sum of transfer and login amounts over 60m |
| `dev_big_60m` | Device | Transfer or MFS cash-out count with amount at least 10000 over 60m |
| `dev_fail_30m` | Device | Failed login count over 30m |
| `dev_people_60m` | Device | Distinct login or transfer customers over 60m |
| `devices_60m` | Customer | Distinct login devices over 60m |
| `failed_25m`, `failed_logins_{N}m` with N = 20, 30, 45, 60 | Customer | Failed login count over the given window |
| `last_memo`, `last_out_memo` | Account | Memo on the latest transfer, or latest transfer/MFS cash-out respectively |
| `last_reset_method` | Customer | Method of latest password reset |
| `mins_since_device_change`, `mins_since_fail`, `mins_since_login`, `mins_since_reset`, `mins_since_sim_swap` | Customer | Minutes since latest device change, failed login, successful login, password reset and SIM swap respectively |
| `mins_since_out` | Account | Minutes since latest transfer, MFS cash-out, card payment or bill payment |
| `new_device` | Customer | New device ID of latest device change |
| `out_cnt_60m`, `out_count_{N}m` with N = 10, 15, 20, 25, 30 | Account | Outgoing count over the given window, across the four outgoing event types |
| `out_new_sum_90m` | Account | Transfer amount sum over 90m for null or missing first_seen |
| `out_sum_30m_inc`, `out_sum_{N}m` with N = 15, 30, 60, 90 | Account | Outgoing amount sum over the given window, including current only for `_inc` |
| `small_card_10m` | Card | Card payment count with amount at most 100 over 10m |
| `tr_max_60m` | Account | Maximum transfer amount over 60m |

The event-type, enum, and outcome keywords appear in the earlier tables and response sections. Rule Language §1.7 defines the spoken conventions for P02.

## Scoring

Facts and features 18, rule engine 14, concurrency 12, out-of-order handling 12, consequences 12, ledger 10, idempotency 9, validation 7, isolation 6. Non-consequence dimensions multiply their weight by the fraction of checks passed. The consequence score uses fraud Taka held or declined minus 1.5 times legitimate Taka held or declined, normalized to the correct service and clamped to 0–1 over fraud nights. Ranking uses total score, Taka saved, then the explanation video.

## Ambiguities and implementation choices

- Decision precedence across different matched outcomes and duplicate reason handling are unspecified. `app.rules.aggregate` uses the first matching decision and keeps all matched reason codes in evaluation order, including repeats and NONE. A final DECLINE can freeze if any matched DECLINE rule requests it.
- The MFS cash-out request schema omits `device_id`, while `f.dev_big_60m` names MFS cash-outs. HTTP validation follows the request schema and removes an extra `device_id` from a cash-out before storing the event. Cash-outs therefore contribute no history to device groups, and the device-grouped fact is missing on the current cash-out. The raw extra field is retained for duplicate comparison.
- Gap timing granularity is unspecified for multiple disjoint holes. A buffered delivery starts the clock for the missing sequence before it. Once its deadline expires, the sequencer advances to the lowest buffered sequence and rechecks any remaining gap against the remaining deliveries' arrival times.
- The duplicate example describes the same payload. The implementation compares the full parsed object, including extra fields and `received_at`, with object key order ignored and strict value types.
- Contradictory verdicts are outside the published lifecycle. The first verdict on an open hold settles the reservation. Any FRAUD verdict referencing a processed transfer contributes the payee fact as required by Problem Statement §10.4.
- New deliveries beyond SESSION_END are outside the declared night. They receive UNKNOWN_SESSION while prior replay and skipped-slot records remain available.
