"""Official fact names and historical aggregations from Rule Language §2."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Iterable, Literal

from .models import Event, OUTGOING, Value

ACCOUNT = "account_id"
CUSTOMER = "customer.id"
CARD = "card_id"
DEVICE = "device_id"
PAYEE = "counterparty.account_id"

BILL = frozenset({"BILL_PAY"})
CARDS = frozenset({"CARD_TXN"})
CASH = frozenset({"MFS_CASHOUT"})
LOGIN = frozenset({"LOGIN"})
TRANSFERS = frozenset({"TRANSFER"})
RESET = frozenset({"PASSWORD_RESET"})
CHANGE = frozenset({"DEVICE_CHANGE"})
SIM = frozenset({"SIM_SWAP"})
BENEFICIARY = frozenset({"BENEFICIARY_ADD"})

EVENT_FACTS = frozenset("event." + path for path in """
    type amount account_id customer.id customer.segment customer.age_band
    customer.account_age_days customer.last_active_days customer.avg_monthly_out
    customer.home_geo geo device_id rail memo counterparty.account_id counterparty.bank
    counterparty.name counterparty.first_seen agent_id card_id merchant.id merchant.category
    merchant.country entry_mode biller_category source source_country success old_device_id
    new_device_id method beneficiary.account_id beneficiary.bank beneficiary.name ref_seq verdict
""".split())


def field(event: Event, path: str) -> Value:
    value = event.data
    for component in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(component)
    return value


def minutes_since(current: Event, previous: Event) -> int:
    return (current.ts - previous.ts) // timedelta(minutes=1)


def failed(event: Event) -> bool:
    return field(event, "success") is False


def succeeded(event: Event) -> bool:
    return field(event, "success") is True


def big(event: Event) -> bool:
    return field(event, "amount") >= 10000


def small(event: Event) -> bool:
    return field(event, "amount") <= 100


def new_payee(event: Event) -> bool:
    return field(event, "counterparty.first_seen") is None


@dataclass(frozen=True, slots=True)
class Feature:
    key: str
    kinds: frozenset[str]
    operation: Literal["count", "sum", "distinct", "max", "latest", "minutes"] = "count"
    window: int | None = None
    path: str = "amount"
    include_current: bool = False
    predicate: Callable[[Event], bool] | None = None

    def read(self, current: Event, history: Iterable[Event]) -> Value:
        key_value = field(current, self.key)
        if key_value is None:
            return None
        rows = [
            event for event in history
            if self.qualifies(event, current, key_value)
        ]
        if self.include_current and self.qualifies(current, current, key_value):
            rows.append(current)
        if self.operation == "count":
            return len(rows)
        if self.operation == "latest":
            return field(rows[-1], self.path) if rows else None
        if self.operation == "minutes":
            return minutes_since(current, rows[-1]) if rows else None

        values = [value for event in rows if (value := field(event, self.path)) is not None]
        if self.operation == "distinct":
            return len({(type(value), value) for value in values})
        if self.operation == "sum":
            return sum(values)
        return max(values, default=None)

    def qualifies(self, event: Event, current: Event, key_value: Value) -> bool:
        candidate = field(event, self.key)
        return (
            event.kind in self.kinds
            and type(candidate) is type(key_value)
            and candidate == key_value
            and (
                self.window is None
                or timedelta(0) <= current.ts - event.ts <= timedelta(minutes=self.window)
            )
            and (self.predicate is None or self.predicate(event))
        )


FEATURES = {"f." + name: feature for name, feature in {
    "agents_90m": Feature(ACCOUNT, CASH, "distinct", 90, "agent_id", True),
    "bills_20m": Feature(ACCOUNT, BILL, window=20),
    "card_30m": Feature(CARD, CARDS, window=30),
    "card_cnt_5m": Feature(CARD, CARDS, window=5),
    "card_count_10m": Feature(CARD, CARDS, window=10),
    "card_max_120m": Feature(CARD, CARDS, "max", 120, include_current=True),
    "card_max_30m": Feature(CARD, CARDS, "max", 30),
    "card_txn_15m": Feature(CARD, CARDS, window=15),
    "cash_count_60m": Feature(CUSTOMER, CASH, window=60),
    "cash_max_45m": Feature(ACCOUNT, CASH, "max", 45),
    "cashouts_10m": Feature(ACCOUNT, CASH, window=10),
    "cp_senders_30m": Feature(PAYEE, TRANSFERS, "distinct", 30, ACCOUNT, True),
    "cust_amt_60m": Feature(CUSTOMER, TRANSFERS | LOGIN, "sum", 60),
    "dev_big_60m": Feature(DEVICE, TRANSFERS | CASH, window=60, predicate=big),
    "dev_fail_30m": Feature(DEVICE, LOGIN, window=30, predicate=failed),
    "dev_people_60m": Feature(DEVICE, LOGIN | TRANSFERS, "distinct", 60, CUSTOMER),
    "devices_60m": Feature(CUSTOMER, LOGIN, "distinct", 60, DEVICE),
    "failed_25m": Feature(CUSTOMER, LOGIN, window=25, predicate=failed),
    **{f"failed_logins_{n}m": Feature(CUSTOMER, LOGIN, window=n, predicate=failed)
       for n in (20, 30, 45, 60)},
    "last_memo": Feature(ACCOUNT, TRANSFERS, "latest", path="memo"),
    "last_out_memo": Feature(ACCOUNT, TRANSFERS | CASH, "latest", path="memo"),
    "last_reset_method": Feature(CUSTOMER, RESET, "latest", path="method"),
    "mins_since_device_change": Feature(CUSTOMER, CHANGE, "minutes"),
    "mins_since_fail": Feature(CUSTOMER, LOGIN, "minutes", predicate=failed),
    "mins_since_login": Feature(CUSTOMER, LOGIN, "minutes", predicate=succeeded),
    "mins_since_out": Feature(ACCOUNT, OUTGOING, "minutes"),
    "mins_since_reset": Feature(CUSTOMER, RESET, "minutes"),
    "mins_since_sim_swap": Feature(CUSTOMER, SIM, "minutes"),
    "new_device": Feature(CUSTOMER, CHANGE, "latest", path="new_device_id"),
    "out_cnt_60m": Feature(ACCOUNT, OUTGOING, window=60),
    **{f"out_count_{n}m": Feature(ACCOUNT, OUTGOING, window=n)
       for n in (10, 15, 20, 25, 30)},
    "out_new_sum_90m": Feature(ACCOUNT, TRANSFERS, "sum", 90, predicate=new_payee),
    "out_sum_30m_inc": Feature(ACCOUNT, OUTGOING, "sum", 30, include_current=True),
    **{f"out_sum_{n}m": Feature(ACCOUNT, OUTGOING, "sum", n) for n in (15, 30, 60, 90)},
    "payers_60m": Feature(PAYEE, TRANSFERS, "distinct", 60, ACCOUNT),
    "senders_15m": Feature(PAYEE, TRANSFERS, "distinct", 15, ACCOUNT, True),
    "senders_to_cp_60m": Feature(PAYEE, TRANSFERS, "distinct", 60, ACCOUNT, True),
    "small_card_10m": Feature(CARD, CARDS, window=10, predicate=small),
    "tr_max_60m": Feature(ACCOUNT, TRANSFERS, "max", 60),
}.items()}


@dataclass(frozen=True, slots=True)
class FactContext:
    current: Event
    history: list[Event]
    balance: int
    fraudulent_payees: set[str]

    def read(self, name: str) -> Value:
        if name in EVENT_FACTS:
            return field(self.current, name.removeprefix("event."))
        if name in FEATURES:
            return FEATURES[name].read(self.current, self.history)
        if self.current.kind not in OUTGOING:
            return None
        if name in BUILTINS:
            return BUILTINS[name](self)
        if self.current.kind == "TRANSFER" and name in TRANSFER_FACTS:
            return TRANSFER_FACTS[name](self)
        return None


def geo_is_home(ctx: FactContext) -> Value:
    geo = field(ctx.current, "geo")
    return None if geo is None else geo == field(ctx.current, "customer.home_geo")


def amount_pct(ctx: FactContext) -> int:
    return field(ctx.current, "amount") * 100 // max(1, field(ctx.current, "customer.avg_monthly_out"))


def first_seen_days(ctx: FactContext) -> Value:
    first_seen = field(ctx.current, "counterparty.first_seen")
    return None if first_seen is None else (ctx.current.ts.date() - date.fromisoformat(first_seen)).days


def beneficiary_age(ctx: FactContext) -> Value:
    customer = field(ctx.current, CUSTOMER)
    payee = field(ctx.current, PAYEE)
    for event in reversed(ctx.history):
        if (
            event.kind in BENEFICIARY and field(event, CUSTOMER) == customer
            and field(event, "beneficiary.account_id") == payee
        ):
            return minutes_since(ctx.current, event)
    return None


BUILTINS = {
    "account.balance": lambda ctx: ctx.balance,
    "txn.hour": lambda ctx: ctx.current.ts.hour,
    "txn.geo_is_home": geo_is_home,
    "txn.amount_pct_of_monthly_avg": amount_pct,
}
TRANSFER_FACTS = {
    "counterparty.is_new": lambda ctx: new_payee(ctx.current),
    "counterparty.first_seen_days": first_seen_days,
    "counterparty.confirmed_fraud": lambda ctx: field(ctx.current, PAYEE) in ctx.fraudulent_payees,
    "counterparty.mins_since_beneficiary_add": beneficiary_age,
}
OUTPUT_FACTS = FEATURES.keys() | BUILTINS.keys() | TRANSFER_FACTS.keys()
