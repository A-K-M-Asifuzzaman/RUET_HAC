# Historical feature reference

This file is generated from the live registry in [`app/features.py`](../app/features.py) (`FEATURES`, `BUILTINS`, `TRANSFER_FACTS`, `EVENT_FACTS`). The compiler's grounding table in [`app/translator.py`](../app/translator.py) is asserted to name exactly the same 49 features. Nothing here is hand-maintained, so it cannot describe a feature the engine lacks.

## Shared semantics

- **History.** A feature reads the session's processed history: every valid event already applied in sequence order, whatever its decision. That includes events applied before a `RULES_UPDATE`. Invalid events, and events still waiting in the pending buffer, are not history.
- **Grouping.** An event qualifies only when its grouping key has the same JSON type and value as the current event's key. A missing key on the current event makes the feature missing.
- **Windows.** Both ends are inclusive: `0 ≤ current.ts − event.ts ≤ N minutes`.
- **Current event.** It is excluded unless the feature is marked *inclusive*, in which case it counts if it qualifies. In spoken rules this has to be stated, for example "including this one" or "(and this one)".
- **Missing versus zero.** Counts, sums and distinct counts return `0` when nothing qualifies. Maximum, latest and minutes-since features return missing (`null`), and every comparison except `is_missing` is false on missing.
- **Values.** Sums and maximums skip events without the field. Distinct counts treat values of different JSON types as different.

## The 49 features


### Grouped by account

| Feature | Measure | Events | Window | Filter | Current event | When nothing qualifies |
| --- | --- | --- | --- | --- | --- | --- |
| `f.agents_90m` | Distinct `agent_id` | MFS cash-outs | 90 min | — | included | 0 |
| `f.bills_20m` | Count | bill payments | 20 min | — | excluded | 0 |
| `f.cash_max_45m` | Largest `amount` | MFS cash-outs | 45 min | — | excluded | missing |
| `f.cashouts_10m` | Count | MFS cash-outs | 10 min | — | excluded | 0 |
| `f.last_memo` | Latest `memo` | transfers | whole night | — | excluded | missing |
| `f.last_out_memo` | Latest `memo` | transfers, MFS cash-outs | whole night | — | excluded | missing |
| `f.mins_since_out` | Minutes since latest | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | whole night | — | excluded | missing |
| `f.out_cnt_60m` | Count | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 60 min | — | excluded | 0 |
| `f.out_count_10m` | Count | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 10 min | — | excluded | 0 |
| `f.out_count_15m` | Count | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 15 min | — | excluded | 0 |
| `f.out_count_20m` | Count | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 20 min | — | excluded | 0 |
| `f.out_count_25m` | Count | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 25 min | — | excluded | 0 |
| `f.out_count_30m` | Count | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 30 min | — | excluded | 0 |
| `f.out_new_sum_90m` | Sum of `amount` | transfers | 90 min | `counterparty.first_seen` is null | excluded | 0 |
| `f.out_sum_15m` | Sum of `amount` | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 15 min | — | excluded | 0 |
| `f.out_sum_30m` | Sum of `amount` | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 30 min | — | excluded | 0 |
| `f.out_sum_30m_inc` | Sum of `amount` | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 30 min | — | included | 0 |
| `f.out_sum_60m` | Sum of `amount` | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 60 min | — | excluded | 0 |
| `f.out_sum_90m` | Sum of `amount` | all outgoing (transfers, MFS cash-outs, card payments, bill payments) | 90 min | — | excluded | 0 |
| `f.tr_max_60m` | Largest `amount` | transfers | 60 min | — | excluded | missing |

### Grouped by customer

| Feature | Measure | Events | Window | Filter | Current event | When nothing qualifies |
| --- | --- | --- | --- | --- | --- | --- |
| `f.cash_count_60m` | Count | MFS cash-outs | 60 min | — | excluded | 0 |
| `f.cust_amt_60m` | Sum of `amount` | transfers, logins | 60 min | — | excluded | 0 |
| `f.devices_60m` | Distinct `device_id` | logins | 60 min | — | excluded | 0 |
| `f.failed_25m` | Count | logins | 25 min | `success` is false | excluded | 0 |
| `f.failed_logins_20m` | Count | logins | 20 min | `success` is false | excluded | 0 |
| `f.failed_logins_30m` | Count | logins | 30 min | `success` is false | excluded | 0 |
| `f.failed_logins_45m` | Count | logins | 45 min | `success` is false | excluded | 0 |
| `f.failed_logins_60m` | Count | logins | 60 min | `success` is false | excluded | 0 |
| `f.last_reset_method` | Latest `method` | password resets | whole night | — | excluded | missing |
| `f.mins_since_device_change` | Minutes since latest | device changes | whole night | — | excluded | missing |
| `f.mins_since_fail` | Minutes since latest | logins | whole night | `success` is false | excluded | missing |
| `f.mins_since_login` | Minutes since latest | logins | whole night | `success` is true | excluded | missing |
| `f.mins_since_reset` | Minutes since latest | password resets | whole night | — | excluded | missing |
| `f.mins_since_sim_swap` | Minutes since latest | SIM swaps | whole night | — | excluded | missing |
| `f.new_device` | Latest `new_device_id` | device changes | whole night | — | excluded | missing |

### Grouped by card

| Feature | Measure | Events | Window | Filter | Current event | When nothing qualifies |
| --- | --- | --- | --- | --- | --- | --- |
| `f.card_30m` | Count | card payments | 30 min | — | excluded | 0 |
| `f.card_cnt_5m` | Count | card payments | 5 min | — | excluded | 0 |
| `f.card_count_10m` | Count | card payments | 10 min | — | excluded | 0 |
| `f.card_max_120m` | Largest `amount` | card payments | 120 min | — | included | missing |
| `f.card_max_30m` | Largest `amount` | card payments | 30 min | — | excluded | missing |
| `f.card_txn_15m` | Count | card payments | 15 min | — | excluded | 0 |
| `f.small_card_10m` | Count | card payments | 10 min | amount ≤ 100 | excluded | 0 |

### Grouped by device

| Feature | Measure | Events | Window | Filter | Current event | When nothing qualifies |
| --- | --- | --- | --- | --- | --- | --- |
| `f.dev_big_60m` | Count | transfers, MFS cash-outs | 60 min | amount ≥ 10000 | excluded | 0 |
| `f.dev_fail_30m` | Count | logins | 30 min | `success` is false | excluded | 0 |
| `f.dev_people_60m` | Distinct `customer.id` | transfers, logins | 60 min | — | excluded | 0 |

### Grouped by payee account

| Feature | Measure | Events | Window | Filter | Current event | When nothing qualifies |
| --- | --- | --- | --- | --- | --- | --- |
| `f.cp_senders_30m` | Distinct `account_id` | transfers | 30 min | — | included | 0 |
| `f.payers_60m` | Distinct `account_id` | transfers | 60 min | — | excluded | 0 |
| `f.senders_15m` | Distinct `account_id` | transfers | 15 min | — | included | 0 |
| `f.senders_to_cp_60m` | Distinct `account_id` | transfers | 60 min | — | included | 0 |

## Built-in facts (8)

Built-ins exist only on outgoing money events (`TRANSFER`, `MFS_CASHOUT`, `CARD_TXN`, `BILL_PAY`). The four `counterparty.*` facts exist only on `TRANSFER`. On other events they read as missing.

| Fact | Value |
| --- | --- |
| `account.balance` | Available source balance before this event |
| `txn.hour` | Local civil hour of `ts` |
| `txn.geo_is_home` | `geo` equals `customer.home_geo` exactly; missing without `geo` |
| `txn.amount_pct_of_monthly_avg` | `amount × 100 // max(1, avg_monthly_out)` |
| `counterparty.is_new` | `counterparty.first_seen` is null |
| `counterparty.first_seen_days` | Days from `first_seen` to the event date; missing when null |
| `counterparty.confirmed_fraud` | The payee was marked by an earlier `FRAUD` verdict on a processed transfer |
| `counterparty.mins_since_beneficiary_add` | Minutes since the same customer saved this payee; missing if never |

## Event fields (36)

Read from the current event as `event.<path>`. A path the event type doesn't carry reads as missing. Event fields are never listed in a response's `facts`.

`account_id`, `agent_id`, `amount`, `beneficiary.account_id`, `beneficiary.bank`, `beneficiary.name`, `biller_category`, `card_id`, `counterparty.account_id`, `counterparty.bank`, `counterparty.first_seen`, `counterparty.name`, `customer.account_age_days`, `customer.age_band`, `customer.avg_monthly_out`, `customer.home_geo`, `customer.id`, `customer.last_active_days`, `customer.segment`, `device_id`, `entry_mode`, `geo`, `memo`, `merchant.category`, `merchant.country`, `merchant.id`, `method`, `new_device_id`, `old_device_id`, `rail`, `ref_seq`, `source`, `source_country`, `success`, `type`, `verdict`.
