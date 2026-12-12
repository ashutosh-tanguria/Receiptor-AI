"""Shared expense allocations, settlements and cash-fund accounting in minor units."""

import hashlib
import json
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from pydantic import Field, field_validator
from sqlalchemy import select

from .db import ExpenseGroup, GroupAllocation, GroupEvent
from .finance import rounded, units
from .schema import StrictModel, exponent, iso_date, number

FUND = "fund"
MAX_EVENTS = 450


class GroupInput(StrictModel):
    name: str = Field(min_length=1, max_length=60)
    currency: str = Field(min_length=3, max_length=3)
    participants: list[str] = Field(min_length=2, max_length=24)

    @field_validator("name")
    @classmethod
    def name_valid(cls, value):
        if not value.strip() or not value.isprintable():
            raise ValueError("Enter a group name")
        return value.strip()

    @field_validator("currency")
    @classmethod
    def currency_valid(cls, value):
        code = value.upper()
        if exponent(code) is None:
            raise ValueError("Enter a supported ISO currency")
        return code

    @field_validator("participants")
    @classmethod
    def names_valid(cls, values):
        names = [value.strip() for value in values]
        if any(not 1 <= len(name) <= 60 or not name.isprintable() for name in names):
            raise ValueError("Each participant needs a readable name")
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("Participant names must be distinct within a group")
        return names


class GroupMutation(StrictModel):
    revision: int = Field(ge=0, le=MAX_EVENTS)
    request_key: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class SharedItem(StrictModel):
    description: str = Field(min_length=1, max_length=120)
    amount: str = Field(min_length=1, max_length=32)
    participants: list[str] = Field(min_length=1, max_length=24)


class AllocationInput(GroupMutation):
    receipt_id: str = Field(min_length=1, max_length=36)
    amount: str = Field(min_length=1, max_length=32)
    method: Literal["equal", "exact", "percentage", "weighted", "items"]
    shares: dict[str, str] = Field(default_factory=dict, max_length=24)
    items: list[SharedItem] = Field(default_factory=list, max_length=30)
    paid: dict[str, str] = Field(default_factory=dict, max_length=25)
    preview: bool = False


class TransferInput(GroupMutation):
    kind: Literal["settlement", "contribution", "fund_return", "reimbursement"]
    sender: str | None = Field(None, max_length=36)
    receiver: str | None = Field(None, max_length=36)
    amount: str = Field(min_length=1, max_length=32)
    date: str = Field(min_length=10, max_length=10)
    status: Literal["pending", "confirmed"] = "confirmed"
    note: str = Field("", max_length=180)
    evidence_id: str | None = Field(None, max_length=36)

    @field_validator("date")
    @classmethod
    def date_valid(cls, value):
        if iso_date(value) is None:
            raise ValueError("Use YYYY-MM-DD")
        return value

    @field_validator("note")
    @classmethod
    def note_valid(cls, value):
        if value and not value.isprintable():
            raise ValueError("Use a single line for the note")
        return value.strip()


class TransferDecision(GroupMutation):
    action: Literal["confirm", "reverse"]


def minor(value, currency, *, allow_zero=False):
    amount = number(value)
    step = units(currency)
    if amount is None or amount < 0 or (not allow_zero and amount == 0) or amount % step:
        raise ValueError(f"Use a positive amount with valid {currency} precision")
    return int(amount / step)


def display(minor_amount, currency):
    return rounded(Decimal(minor_amount) * units(currency), currency)


def split(total, participants, method, shares, currency):
    selected = [person for person in participants if person in shares]
    if not selected or len(selected) != len(shares):
        raise ValueError("Select participants from this group")
    if method == "exact":
        amounts = {person: minor(shares[person], currency, allow_zero=True) for person in selected}
        if sum(amounts.values()) != total:
            raise ValueError("Exact shares must add up to the allocated amount")
        return amounts
    weights = [Decimal(1) for _ in selected] if method == "equal" else [number(shares[p]) for p in selected]
    if any(weight is None or weight < 0 for weight in weights):
        raise ValueError("Use non-negative shares")
    if method == "percentage" and sum(weights) != Decimal(100):
        raise ValueError("Percentages must add up to 100")
    if not sum(weights):
        raise ValueError("At least one share must have a positive weight")
    return apportion(total, selected, weights)


def apportion(total, selected, weights):
    exact_weights = [Fraction(weight) for weight in weights]
    denominator = sum(exact_weights)
    quotas = [Fraction(total) * weight / denominator for weight in exact_weights]
    floors = [int(quota) for quota in quotas]
    by_remainder = sorted(range(len(quotas)), key=lambda index: (floors[index] - quotas[index], index))
    for index in by_remainder[: total - sum(floors)]:
        floors[index] += 1
    return dict(zip(selected, floors, strict=True))


def item_split(total, people, items, currency):
    if not items:
        raise ValueError("Add at least one receipt item")
    shares = dict.fromkeys(people, 0)
    saved = []
    for item in items:
        amount = minor(item.amount, currency)
        description = item.description.strip()
        if not description or not description.isprintable():
            raise ValueError("Enter a readable item description")
        if len(set(item.participants)) != len(item.participants):
            raise ValueError("Select each participant once per item")
        item_shares = split(amount, people, "equal", dict.fromkeys(item.participants, ""), currency)
        for person, share in item_shares.items():
            shares[person] += share
        saved.append(
            {
                "description": description,
                "amount": display(amount, currency),
                "participants": item.participants,
            }
        )
    active = {key: value for key, value in shares.items() if value}
    adjustment = total - sum(active.values())
    return apportion(total, active, active.values()), saved, display(adjustment, currency)


def allocation_plan(body, group, receipt):
    if receipt["currency"] != group.currency or not receipt["financial_ready"]:
        raise ValueError("Choose a verified receipt in the group currency")
    maximum = minor(receipt["total"], group.currency)
    amount = minor(body.amount, group.currency)
    if amount > maximum:
        raise ValueError("The allocated share exceeds the expense total")
    people = [person["id"] for person in group.participants]
    if body.paid.keys() - {*people, FUND}:
        raise ValueError("Select payers from this group")
    paid = {key: minor(value, group.currency, allow_zero=True) for key, value in body.paid.items()}
    paid = {key: value for key, value in paid.items() if value}
    unfunded = amount - sum(paid.values())
    if unfunded < 0:
        raise ValueError("Payer amounts exceed the allocated expense")
    if body.method == "items":
        shares, items, adjustment = item_split(amount, people, body.items, group.currency)
    else:
        shares = split(amount, people, body.method, body.shares, group.currency)
        items, adjustment = [], None
    return {
        "receipt_id": receipt["id"],
        "merchant": receipt["merchant"],
        "date": receipt["date"],
        "original": maximum,
        "amount": amount,
        "method": body.method,
        "paid": paid,
        "unfunded": unfunded,
        "shares": shares,
        "items": items,
        "item_adjustment": adjustment,
    }


def ledger_state(people, allocations, events):
    balances = {
        person: {
            "paid": 0,
            "owes": 0,
            "net": 0,
            "contributed": 0,
            "returned": 0,
            "reimbursed": 0,
            "sent": 0,
            "received": 0,
        }
        for person in people
    }
    fund = {"contributions": 0, "spent": 0, "returned": 0, "reimbursed": 0, "remaining": 0}
    transfers = {}
    for expense in allocations:
        for person, amount in expense["paid"].items():
            if person == FUND:
                fund["spent"] += amount
            else:
                balances[person]["paid"] += amount
        for person, amount in expense["shares"].items():
            balances[person]["owes"] += amount
    for event in events:
        if event.kind in ("settlement", "contribution", "fund_return", "reimbursement"):
            transfers[event.id] = {"id": event.id, "kind": event.kind, **event.data}
        elif event.kind in ("confirm", "reverse"):
            original = transfers[event.data["target"]]
            original["status"] = "confirmed" if event.kind == "confirm" else "reversed"
    for transfer in transfers.values():
        if transfer["status"] != "confirmed":
            continue
        sender, receiver = transfer.get("sender"), transfer.get("receiver")
        amount = transfer["amount"]
        match transfer["kind"]:
            case "settlement":
                balances[sender]["sent"] += amount
                balances[receiver]["received"] += amount
            case "contribution":
                balances[sender]["contributed"] += amount
                fund["contributions"] += amount
            case "fund_return":
                balances[receiver]["returned"] += amount
                fund["returned"] += amount
            case "reimbursement":
                balances[receiver]["reimbursed"] += amount
                fund["reimbursed"] += amount
    for entry in balances.values():
        entry["net"] = (
            entry["paid"]
            - entry["owes"]
            + entry["sent"]
            - entry["received"]
            + entry["contributed"]
            - entry["returned"]
            - entry["reimbursed"]
        )
    fund["remaining"] = fund["contributions"] - fund["spent"] - fund["returned"] - fund["reimbursed"]
    return balances, fund, list(transfers.values())


def suggestions(balances):
    debtors = [[person, -values["net"]] for person, values in balances.items() if values["net"] < 0]
    creditors = [[person, values["net"]] for person, values in balances.items() if values["net"] > 0]
    result = []
    debtor = creditor = 0
    while debtor < len(debtors) and creditor < len(creditors):
        sender, debt = debtors[debtor]
        receiver, credit = creditors[creditor]
        amount = min(debt, credit)
        result.append({"sender": sender, "receiver": receiver, "amount": amount})
        debtors[debtor][1] -= amount
        creditors[creditor][1] -= amount
        debtor += int(debt == amount)
        creditor += int(credit == amount)
    return result


def validate_transfer(kind, item, balances, fund):
    sender, receiver = item.get("sender"), item.get("receiver")
    amount = item["amount"]
    if kind == "settlement":
        if sender not in balances or receiver not in balances or sender == receiver:
            raise ValueError("Select two different group participants")
        if amount > min(-balances[sender]["net"], balances[receiver]["net"]):
            raise ValueError("Settlement exceeds the current amounts owed or receivable")
    elif kind == "contribution":
        if sender not in balances or receiver is not None:
            raise ValueError("Choose the participant who advanced the funds")
    else:
        if sender is not None or receiver not in balances:
            raise ValueError("Choose the participant receiving the funds")
        available = balances[receiver]
        cap = (
            available["contributed"] - available["returned"]
            if kind == "fund_return"
            else available["paid"] - available["reimbursed"]
        )
        if amount > min(cap, fund["remaining"]):
            raise ValueError("The amount exceeds the fund cash or the participant's eligible amount")


def render_numbers(data, currency):
    return {key: display(value, currency) if isinstance(value, int) else value for key, value in data.items()}


def get_group_data(session, group):
    allocations = list(
        session.scalars(
            select(GroupAllocation)
            .where(GroupAllocation.group_id == group.id)
            .order_by(GroupAllocation.receipt_id)
        )
    )
    events = list(
        session.scalars(
            select(GroupEvent).where(GroupEvent.group_id == group.id).order_by(GroupEvent.revision)
        )
    )
    people = [person["id"] for person in group.participants]
    balances, fund, transfers = ledger_state(people, [item.data for item in allocations], events)
    return allocations, events, balances, fund, transfers


def group_receipt_rows(session, workspace, group, own_rows=None):
    from .db import Receipt, Workspace
    from .ledger import make_snapshot

    rows = own_rows if own_rows is not None else make_snapshot(session, workspace)["rows"]
    allocated = session.execute(
        select(Receipt.id, Receipt.workspace_id)
        .join(GroupAllocation, GroupAllocation.receipt_id == Receipt.id)
        .where(GroupAllocation.group_id == group.id, Receipt.workspace_id != workspace.id)
    ).all()
    sources = {workspace_id for _, workspace_id in allocated}
    shared_ids = {identifier for identifier, _ in allocated}
    shared = []
    for source in session.scalars(select(Workspace).where(Workspace.id.in_(sources), ~Workspace.deleting)):
        shared.extend(row for row in make_snapshot(session, source)["rows"] if row["id"] in shared_ids)
    return [*rows, *shared], {row["id"] for row in rows}


def group_view(session, group, rows):
    allocations, events, balances, fund, transfers = get_group_data(session, group)
    by_id = {row["id"]: row for row in rows}
    mapped, stale = [], []
    for allocation in allocations:
        saved = allocation.data
        row = by_id.get(allocation.receipt_id)
        needs_review = (
            not row
            or not eligible_receipt(row, group.currency)
            or number(row["total"]) != number(display(saved["original"], group.currency))
        )
        if needs_review:
            stale.append(allocation.receipt_id)
        mapped.append(
            {
                **render_numbers(saved, group.currency),
                "stale": needs_review,
                "merchant": row["merchant"] if row else saved["merchant"],
                "shares": render_numbers(saved["shares"], group.currency),
                "paid": render_numbers(saved["paid"], group.currency),
            }
        )
    fingerprint = hashlib.sha256(
        json.dumps(
            [
                group.id,
                group.revision,
                [(row["receipt_id"], row["merchant"], row["stale"]) for row in mapped],
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    assigned = {
        record
        for record in session.scalars(
            select(GroupAllocation.receipt_id)
            .join(ExpenseGroup)
            .where(ExpenseGroup.workspace_id == group.workspace_id, ExpenseGroup.id != group.id)
        )
    }
    return {
        "id": group.id,
        "name": group.name,
        "currency": group.currency,
        "revision": group.revision,
        "participants": group.participants,
        "allocations": mapped,
        "stale": stale,
        "fingerprint": fingerprint,
        "eligible_receipts": [
            {key: row[key] for key in ("id", "merchant", "total", "date")}
            for row in rows
            if row["id"] not in assigned and eligible_receipt(row, group.currency)
        ],
        "allocated_total": display(sum(item.data["amount"] for item in allocations), group.currency),
        "unfunded": display(sum(item.data["unfunded"] for item in allocations), group.currency),
        "balances": {person: render_numbers(balance, group.currency) for person, balance in balances.items()},
        "fund": render_numbers(fund, group.currency),
        "suggestions": []
        if stale
        else [render_numbers(item, group.currency) for item in suggestions(balances)],
        "transfers": [render_numbers(item, group.currency) for item in reversed(transfers)],
        "audit": [
            {"revision": event.revision, "kind": event.kind, "created": event.created}
            for event in reversed(events[-30:])
        ],
    }


def eligible_receipt(row, currency):
    return (
        row["currency"] == currency
        and (row["document_kind"] in ("receipt", "invoice") or row.get("merchant_payment"))
        and row["financial_ready"]
        and (number(row["total"]) or 0) > 0
    )


def groups_overview(session, workspace_id):
    return list(
        session.scalars(
            select(ExpenseGroup)
            .where(ExpenseGroup.workspace_id == workspace_id)
            .order_by(ExpenseGroup.created)
        )
    )
