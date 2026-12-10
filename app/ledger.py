"""Apply the banking pipeline in sequence order within a single night."""

from collections import Counter
from dataclasses import dataclass

from .features import FactContext
from .models import Event, INCOMING, OUTGOING
from .rules import ActiveRules


@dataclass(frozen=True, slots=True)
class Hold:
    source: str
    amount: int
    destination: str | None


def internal_destination(event: Event) -> str | None:
    if event.kind == "TRANSFER" and event.data["rail"] == "INTERNAL":
        return event.data["counterparty"]["account_id"]
    return None


def ack() -> dict:
    return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


class Ledger:
    def __init__(self, accounts: list[dict], capacity: int):
        self.balances = {account["account_id"]: account["balance"] for account in accounts}
        self.capacity = capacity
        self.frozen: set[str] = set()
        self.holds: dict[int, Hold] = {}
        self.holds_by_hour: Counter = Counter()
        self.transfers: dict[int, str] = {}
        self.fraudulent_payees: set[str] = set()
        self.history: list[Event] = []

    def accounts_known(self, event: Event) -> bool:
        if event.kind not in OUTGOING | INCOMING:
            return True
        destination = internal_destination(event)
        return (
            event.data["account_id"] in self.balances
            and (destination is None or destination in self.balances)
        )

    def apply(self, event: Event, rules: ActiveRules) -> dict:
        if event.kind in OUTGOING | INCOMING:
            result = self.apply_money(event, rules)
            if event.kind == "TRANSFER":
                self.transfers[event.seq] = event.data["counterparty"]["account_id"]
        else:
            if event.kind == "ANALYST_VERDICT":
                self.apply_verdict(event)
            result = ack()
        self.history.append(event)
        return result

    def apply_verdict(self, event: Event) -> None:
        reference = event.data["ref_seq"]
        hold = self.holds.pop(reference, None)
        if event.data["verdict"] == "FRAUD":
            if reference in self.transfers:
                self.fraudulent_payees.add(self.transfers[reference])
            if hold is not None:
                self.balances[hold.source] += hold.amount
        elif hold is not None and hold.destination is not None:
            self.balances[hold.destination] += hold.amount

    def apply_money(self, event: Event, rules: ActiveRules) -> dict:
        account = event.data["account_id"]
        amount = event.data["amount"]
        result = ack()
        if event.kind in INCOMING:
            self.balances[account] += amount
            result.update(decision="APPROVE", explanation="Incoming funds credited.")
        elif account in self.frozen:
            result.update(
                decision="DECLINE", reason_codes=["ACCOUNT_FROZEN"],
                explanation="The source account is frozen.",
            )
        elif self.balances[account] < amount:
            result.update(
                decision="DECLINE", reason_codes=["INSUFFICIENT_FUNDS"],
                explanation="The available balance is below the payment amount.",
            )
        else:
            context = FactContext(event, self.history, self.balances[account], self.fraudulent_payees)
            evaluation = rules.evaluate(context)
            decision = evaluation.decision
            reasons = evaluation.reasons
            source = ", ".join(evaluation.matched) or "the ruleset default"
            explanation = f"{decision} by {source} ({', '.join(reasons)})."
            hour = (event.ts.date(), event.ts.hour)
            if decision == "HOLD" and self.holds_by_hour[hour] >= self.capacity:
                decision = "APPROVE"
                reasons = ["HOLD_CAPACITY_EXCEEDED"]
                explanation += " Hourly hold capacity was exhausted, so the payment was approved."

            if decision == "DECLINE" and evaluation.freeze:
                self.frozen.add(account)
                result["actions"] = [{"type": "FREEZE", "account_id": account}]
                explanation += " The account was frozen."

            destination = internal_destination(event)
            if decision == "HOLD":
                self.balances[account] -= amount
                self.holds[event.seq] = Hold(account, amount, destination)
                self.holds_by_hour[hour] += 1
            elif decision == "APPROVE":
                self.balances[account] -= amount
                if destination is not None:
                    self.balances[destination] += amount
            result.update(
                decision=decision, reason_codes=reasons, matched_rules=evaluation.matched,
                facts=evaluation.facts, explanation=explanation,
            )

        result["balance_after"] = self.balances[account]
        return result
