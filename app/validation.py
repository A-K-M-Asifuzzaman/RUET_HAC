"""Validate and project the wire envelope and its event-specific fields."""

from datetime import date, datetime
import re
from typing import Callable, TypeAlias, get_args

from .models import Decision, Event, Reason


class InvalidEvent(ValueError):
    pass


Check: TypeAlias = type | frozenset | Callable[[object], bool] | dict[str, "Check"]


def date_valid(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def timestamp(value: object) -> datetime:
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+06:00", value
    ):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise InvalidEvent("INVALID_FIELD")


def valid_timestamp(value: object) -> bool:
    timestamp(value)
    return True


def positive(value: object) -> bool:
    return type(value) is int and value > 0


def nonnegative(value: object) -> bool:
    return type(value) is int and value >= 0


def nullable_date(value: object) -> bool:
    return value is None or date_valid(value)


def project(data: dict, schema: dict[str, Check]) -> dict:
    result = {}
    for key, check in schema.items():
        if key not in data or (data[key] is None and check is not nullable_date):
            raise InvalidEvent("MISSING_FIELD")
        value = data[key]
        if isinstance(check, dict):
            if type(value) is not dict:
                raise InvalidEvent("INVALID_FIELD")
            value = project(value, check)
        elif isinstance(check, type):
            if type(value) is not check:
                raise InvalidEvent("INVALID_FIELD")
        elif isinstance(check, frozenset):
            if type(value) is not str or value not in check:
                raise InvalidEvent("INVALID_FIELD")
        elif not check(value):
            raise InvalidEvent("INVALID_FIELD")
        result[key] = value
    return result


CUSTOMER = {
    "id": str,
    "segment": frozenset({"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}),
    "age_band": frozenset({"18-25", "26-35", "36-45", "46-59", "60+"}),
    "account_age_days": nonnegative,
    "last_active_days": nonnegative,
    "avg_monthly_out": nonnegative,
    "home_geo": str,
}
PAYEE = {"account_id": str, "bank": str, "name": str}
ACCOUNT = {"account_id": str, "customer_id": str, "balance": int}
CONFIG = {
    "night_start": valid_timestamp, "night_end": valid_timestamp,
    "hold_capacity_per_hour": nonnegative, "gap_timeout_ms": nonnegative,
    "accounts": list, "rules": dict,
}
ENVELOPE = {
    "session_id": str, "seq": positive, "type": str,
    "ts": valid_timestamp, "received_at": valid_timestamp,
}
PROFILE = {"customer": CUSTOMER}
MONEY = {**PROFILE, "account_id": str, "amount": positive}
SCHEMAS: dict[str, dict[str, Check]] = {
    "SESSION_START": {"config": CONFIG},
    "SESSION_END": {},
    "RULES_UPDATE": {"rules": dict},
    "ANALYST_VERDICT": {"ref_seq": positive, "verdict": frozenset({"FRAUD", "LEGIT"})},
    "BENEFICIARY_ADD": {**PROFILE, "beneficiary": PAYEE},
    "BILL_PAY": {**MONEY, "biller_category": str},
    "CARD_TXN": {
        **MONEY, "card_id": str, "merchant": {"id": str, "category": str, "country": str},
        "entry_mode": frozenset({"ONLINE", "POS"}),
    },
    "DEVICE_CHANGE": {**PROFILE, "old_device_id": str, "new_device_id": str},
    "LOGIN": {**PROFILE, "device_id": str, "geo": str, "success": bool},
    "MFS_CASHOUT": {**MONEY, "agent_id": str, "geo": str},
    "PASSWORD_RESET": {**PROFILE, "device_id": str, "method": str},
    "REMITTANCE_IN": {**MONEY, "source_country": str},
    "SALARY_CREDIT": {**MONEY, "source": str},
    "SIM_SWAP": PROFILE,
    "TRANSFER": {
        **MONEY, "rail": frozenset({"NPSB", "BEFTN", "RTGS", "INTERNAL"}),
        "device_id": str, "geo": str, "counterparty": {**PAYEE, "first_seen": nullable_date},
    },
}


def project_ruleset(ruleset: dict) -> dict:
    default = {"decision": frozenset(get_args(Decision)), "reason": frozenset(get_args(Reason))}
    result = project(ruleset, {"version": str, "default": default, "rules": list})
    if any(type(rule) is not dict for rule in result["rules"]):
        raise InvalidEvent("INVALID_FIELD")
    schema = {"id": str, "priority": int, "enabled": bool, "text": str}
    result["rules"] = [project(rule, schema) for rule in result["rules"]]
    return result


def validate(payload: dict) -> Event:
    envelope = project(payload, ENVELOPE)
    kind = envelope["type"]
    if kind not in SCHEMAS:
        raise InvalidEvent("UNKNOWN_TYPE")
    ts = timestamp(envelope["ts"])
    seq = envelope["seq"]
    if timestamp(envelope["received_at"]) < ts or (kind == "SESSION_START" and seq != 1):
        raise InvalidEvent("INVALID_FIELD")
    data = {**envelope, **project(payload, SCHEMAS[kind])}
    if kind in {"TRANSFER", "MFS_CASHOUT"} and "memo" in payload:
        memo = payload["memo"]
        if memo is not None and type(memo) is not str:
            raise InvalidEvent("INVALID_FIELD")
        data["memo"] = memo
    if kind == "SESSION_START":
        accounts = data["config"]["accounts"]
        if any(type(account) is not dict for account in accounts):
            raise InvalidEvent("INVALID_FIELD")
        data["config"]["accounts"] = [project(account, ACCOUNT) for account in accounts]
        data["config"]["rules"] = project_ruleset(data["config"]["rules"])
    if kind == "RULES_UPDATE":
        data["rules"] = project_ruleset(data["rules"])
    return Event(envelope["session_id"], seq, kind, ts, data)
