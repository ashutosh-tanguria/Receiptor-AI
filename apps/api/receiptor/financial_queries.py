"""Read-only queries covering shared and reconciled financial records."""

import re
from decimal import Decimal

from .evidence import simplify
from .groups import group_view, groups_overview
from .ledger import make_snapshot


def matches_name(text, name):
    return bool(re.search(rf"(?<!\w){re.escape(simplify(name))}(?!\w)", text))


def extended_answer(session, workspace, question):
    text = simplify(question)
    refers_to_groups = re.search(
        r"\b(?:groups?|owe[sd]?|settlements?|funds?|reimbursements?)\b|\bparticipant balances?\b", text
    )
    refers_to_payments = re.search(r"\b(?:payments?|refunds?)\b", text) and re.search(
        r"\b(?:unmatched|held|pending|unlinked|reconciled|linked|coverage|evidence|received)\b", text
    )
    if not refers_to_groups and not refers_to_payments:
        return None
    snapshot = make_snapshot(session, workspace, include_reconciliation=bool(refers_to_payments))
    result = {
        "answer": "",
        "action": "financial_query",
        "interpretation": "local",
        "fingerprint": snapshot["fingerprint"],
        "citations": [],
        "facts": None,
    }
    if refers_to_payments:
        view = snapshot["reconciliation"]
        state = "linked" if re.search(r"\b(?:reconciled|linked|coverage|evidence)\b", text) else "unmatched"
        if re.search(r"\b(?:pending|held)\b", text):
            state = "held"
        start, end = snapshot["period_start"], snapshot["period_end"]
        rows = [
            payment
            for payment in view["payments"]
            if payment["state"] == state
            and (not start or payment["date"] and payment["date"] >= start)
            and (not end or payment["date"] and payment["date"] <= end)
        ]
        if "pending" in text:
            rows = [payment for payment in rows if payment["status"] == "pending"]
        if "refund" in text:
            rows = [
                payment
                for payment in rows
                if payment["status"] in ("refunded", "partially_refunded", "reversed")
            ]
        result["answer"] = f"{len(rows)} {state} payment records in the current workspace period."
        result["navigation"] = "reconciliation"
        result["facts"] = {"count": len(rows), "payment_state": state}
        result["citations"] = [
            {
                "id": item["receipt_id"],
                "merchant": payment["merchant"] or item["filename"],
                "date": payment["date"],
                "amount": payment["amount"],
            }
            for payment in rows[:20]
            for item in payment["sources"]
            if item["receipt_id"]
        ]
        result["citations"] = list({cite["id"]: cite for cite in result["citations"]}.values())
        return result

    groups = groups_overview(session, workspace.id)
    if not groups:
        return {**result, "answer": "There are no shared expense groups in this workspace."}
    candidates = [group for group in groups if matches_name(text, group.name)]
    if not candidates:
        candidates = [
            group
            for group in groups
            if any(matches_name(text, person["name"]) for person in group.participants)
        ]
    candidates = candidates or groups
    if len(candidates) != 1:
        return {**result, "answer": "Which group? " + ", ".join(group.name for group in candidates[:8]) + "."}

    group = group_view(session, candidates[0], snapshot["rows"])
    result.update({"fingerprint": group["fingerprint"], "navigation": "groups", "group_id": group["id"]})
    currency = group["currency"]
    people = [person for person in group["participants"] if matches_name(text, person["name"])]
    people = people or group["participants"]
    if re.search(r"\bfunds?\b|\btreasury\b", text):
        fund = group["fund"]
        result["answer"] = (
            f"{group['name']} has {currency} {fund['remaining']} in shared funds after transfers and merchant payments."
        )
        result["facts"] = fund
    elif "settlement" in text:
        confirmed = sum(
            item["status"] == "confirmed" and item["kind"] == "settlement" for item in group["transfers"]
        )
        result["answer"] = (
            f"{group['name']} has {confirmed} confirmed settlements. See the group for sender, receiver and amounts."
        )
        result["facts"] = {"confirmed_settlements": confirmed}
    else:
        statements = []
        for person in people:
            balance = group["balances"][person["id"]]
            amount = Decimal(balance["net"])
            statement = (
                f"{person['name']} owes {currency} {abs(amount)}"
                if amount < 0
                else f"{person['name']} can receive {currency} {amount}"
                if amount
                else f"{person['name']} is settled"
            )
            if re.search(r"\b(?:share|paid|personally)\b", text):
                statement = f"{person['name']} has a {currency} {balance['owes']} allocated share and paid {currency} {balance['paid']} to merchants"
            statements.append(statement)
        result["answer"] = f"{group['name']}: " + "; ".join(statements) + "."
        if re.search(r"\b(?:owe|owes) me\b", text):
            result["answer"] += (
                " These are group-wide balances. Open the group to see suggested person-to-person settlements."
            )
        result["facts"] = {"balances": group["balances"], "currency": currency}
    if group["stale"]:
        result["answer"] += (
            " Some receipt allocations require review. These balances reflect the recorded allocations."
        )
    result["citations"] = [
        {"id": row["receipt_id"], "merchant": row["merchant"], "date": row["date"], "amount": row["amount"]}
        for row in group["allocations"][:20]
    ]
    return result
