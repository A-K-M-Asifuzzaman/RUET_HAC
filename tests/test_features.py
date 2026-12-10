from datetime import timedelta

from app.features import BUILTINS, FEATURES, TRANSFER_FACTS, FactContext
from app.models import Event
from .support import MIDNIGHT


def row(seconds, kind, account="A", customer_id="C", **fields):
    data = {"account_id": account, "customer": {"id": customer_id}, **fields}
    return Event("features", seconds + 7201, kind, MIDNIGHT + timedelta(seconds=seconds), data)


def payee(first_seen=None):
    return {"account_id": "payee", "first_seen": first_seen}


def test_every_registered_feature_and_builtin():
    history = [
        row(-7200, "CARD_TXN", card_id="card", amount=950),
        row(-5400, "MFS_CASHOUT", agent_id="z", amount=3),
        row(-5399, "TRANSFER", amount=6, counterparty=payee(), memo="earlier"),
        row(-3600, "TRANSFER", "B", "D", device_id="d", amount=10000, counterparty=payee()),
        row(-3599, "TRANSFER", device_id="d", amount=10001, counterparty=payee("2026-11-01")),
        row(-3598, "MFS_CASHOUT", "B", agent_id="other", amount=41),
        row(-2700, "MFS_CASHOUT", device_id="d", agent_id="z", amount=12000),
        row(-2400, "LOGIN", device_id="e", success=False),
        row(-1800, "LOGIN", device_id="d", success=False),
        row(-1500, "LOGIN", device_id="d", success=False),
        row(-1200, "BILL_PAY", amount=8),
        row(-1199, "LOGIN", device_id="g", success=True),
        row(-1000, "SIM_SWAP"),
        row(-901, "BENEFICIARY_ADD", beneficiary={"account_id": "payee"}),
        row(-900, "TRANSFER", "E", "F", device_id="d", amount=4, counterparty=payee()),
        row(-899, "DEVICE_CHANGE", new_device_id="new"),
        row(-850, "PASSWORD_RESET", method="some method"),
        row(-600, "MFS_CASHOUT", agent_id="a", amount=22),
        row(-599, "CARD_TXN", card_id="card", amount=100),
        row(-300, "CARD_TXN", card_id="card", amount=101),
        row(-60, "TRANSFER", device_id="d", amount=7, counterparty=payee()),
        row(-30, "MFS_CASHOUT", agent_id="b", amount=33),
        row(-1, "LOGIN", "B", "D", device_id="d", success=False),
    ]
    current = row(
        0, "TRANSFER", amount=11, device_id="d", card_id="card",
        customer={"id": "C", "avg_monthly_out": 3, "home_geo": "Dhaka"},
        counterparty=payee("2026-12-10"), geo="Dhaka",
    )
    context = FactContext(current, history, 77, {"payee"})
    expected_features = {
        "agents_90m": 3, "bills_20m": 1, "card_30m": 2, "card_cnt_5m": 1,
        "card_count_10m": 2, "card_max_120m": 950, "card_max_30m": 101, "card_txn_15m": 2,
        "cash_count_60m": 4, "cash_max_45m": 12000, "cashouts_10m": 2, "cp_senders_30m": 2,
        "cust_amt_60m": 10008, "dev_big_60m": 3, "dev_fail_30m": 3, "dev_people_60m": 3,
        "devices_60m": 3, "failed_25m": 1, "failed_logins_20m": 0, "failed_logins_30m": 2,
        "failed_logins_45m": 3, "failed_logins_60m": 3, "last_memo": None,
        "last_out_memo": None, "last_reset_method": "some method", "mins_since_device_change": 14,
        "mins_since_fail": 25, "mins_since_login": 19, "mins_since_out": 0, "mins_since_reset": 14,
        "mins_since_sim_swap": 16, "new_device": "new", "out_cnt_60m": 8, "out_count_10m": 5,
        "out_count_15m": 5, "out_count_20m": 6, "out_count_25m": 6, "out_count_30m": 6,
        "out_new_sum_90m": 13, "out_sum_30m_inc": 282, "out_sum_15m": 263, "out_sum_30m": 271,
        "out_sum_60m": 22272, "out_sum_90m": 22281, "payers_60m": 3, "senders_15m": 2,
        "senders_to_cp_60m": 3, "small_card_10m": 1, "tr_max_60m": 10001,
    }
    assert {key: context.read(key) for key in FEATURES} == {
        "f." + key: value for key, value in expected_features.items()
    }
    assert {key: context.read(key) for key in BUILTINS.keys() | TRANSFER_FACTS.keys()} == {
        "account.balance": 77, "txn.hour": 0, "txn.geo_is_home": True,
        "txn.amount_pct_of_monthly_avg": 366, "counterparty.is_new": False,
        "counterparty.first_seen_days": 1, "counterparty.confirmed_fraud": True,
        "counterparty.mins_since_beneficiary_add": 15,
    }
    assert context.read("f.out_count_60m") is None
    assert context.read("f.failed_logins_25m") is None
    assert context.read("event.ts") is None
    assert context.read("event.counterparty.first_seen") == "2026-12-10"


def test_missing_group_key_and_current_inclusion():
    card = row(0, "CARD_TXN", amount=50, card_id="card", customer={"avg_monthly_out": 0})
    context = FactContext(card, [], 80, set())
    assert context.read("f.card_max_120m") == 50
    assert context.read("f.card_max_30m") is None
    assert context.read("f.small_card_10m") == 0
    assert context.read("f.out_sum_30m_inc") == 50
    assert context.read("f.dev_big_60m") is None
    assert context.read("f.failed_25m") is None
    assert context.read("txn.geo_is_home") is None
    assert context.read("txn.amount_pct_of_monthly_avg") == 5000
    assert context.read("counterparty.confirmed_fraud") is None

    cash = FactContext(row(0, "MFS_CASHOUT", amount=50, agent_id="fresh"), [], 80, set())
    assert cash.read("f.agents_90m") == 1
    assert cash.read("f.cashouts_10m") == 0
    transfer = FactContext(row(0, "TRANSFER", amount=50, counterparty=payee()), [], 80, set())
    assert transfer.read("f.cp_senders_30m") == 1
    assert transfer.read("f.senders_15m") == 1
    assert transfer.read("f.senders_to_cp_60m") == 1
    assert transfer.read("f.payers_60m") == 0
    assert transfer.read("counterparty.is_new") is True
    assert transfer.read("counterparty.first_seen_days") is None
    assert transfer.read("counterparty.confirmed_fraud") is False
