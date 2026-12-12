"""Normalize bounded payment sources and reconcile them against the receipt ledger."""

import csv
import io
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints
from sqlalchemy import select

from .db import PaymentDecision, PaymentImport, digest
from .evidence import good_line, parse_amount, payment_money_claims, payment_names, simplify, source_date
from .finance import rounded, units
from .schema import StrictModel, exponent, number

MAX_ROWS = 50
CSV_FIELDS = ("merchant", "date", "amount", "debit", "credit", "currency", "direction", "status", "reference")
REF = re.compile(
    r"^(?:ref(?:erence)?(?:\s+(?:number|no\.?))?|(?:upi\s+)?transaction\s+(?:id|ref(?:erence)?(?:\s+(?:id|number|no\.?))?)|utr(?:\s+(?:number|no\.?))?)\s*[:#]?\s*([\w*-]+)$",
    re.IGNORECASE,
)
UTR = re.compile(r"^utr(?:\s+(?:number|no\.?))?\s*[:#]?\s*(\d{8,24})(?!\d)", re.IGNORECASE)
TRANSFER_NAME = re.compile(r"^(?:paid to|sent to|received from|payee|merchant)\s*:?\s+(.+)$", re.IGNORECASE)


class CSVInput(StrictModel):
    filename: str = Field(min_length=1, max_length=160)
    content: Annotated[str, StringConstraints(min_length=1, max_length=28_000, strip_whitespace=False)]
    columns: dict[
        Literal[
            "merchant", "date", "amount", "debit", "credit", "currency", "direction", "status", "reference"
        ],
        str,
    ] = Field(default_factory=dict, max_length=9)
    default_currency: str | None = Field(None, max_length=3)
    date_order: Literal["unambiguous", "day_first", "month_first"] = "unambiguous"
    signed_amount: bool = False
    preview: bool = True


class ReconcileInput(StrictModel):
    revision: int = Field(ge=0)
    payment_id: str = Field(min_length=1, max_length=90)
    receipt_id: str = Field(min_length=1, max_length=36)
    action: Literal["link", "unlink", "reject", "restore"]


def one(values):
    present = {value for value in values if value is not None}
    return next(iter(present)) if len(present) == 1 else None


def status_of(text):
    status = simplify(text)
    if re.match(r"^refund (?:credited|received|successful|completed)\b", status):
        return "refunded"
    return (
        one(
            name
            for name, pattern in (
                ("partially_refunded", r"\bpartially refunded\b"),
                ("refunded", r"(?<!partially )\brefunded\b"),
                ("reversed", r"\b(?:reversed|reversal)\b"),
                ("failed", r"\b(?:failed|declined|unsuccessful|failure)\b"),
                ("pending", r"\b(?:pending|processing|in progress)\b"),
                ("successful", r"\b(?:success(?:ful|fully)?|succeeded|completed|settled)\b"),
            )
            if re.search(pattern, status)
        )
        or "unknown"
    )


def direction_of(text):
    return (
        one(
            name
            for name, pattern in (
                ("outgoing", r"\b(?:debit(?:ed)?|outgoing|paid to|sent to|sent)\b"),
                ("incoming", r"\b(?:credit(?:ed)?|incoming|received from|received)\b"),
            )
            if re.search(pattern, simplify(text))
        )
        or "unknown"
    )


def reference_identity(reference):
    ref = re.sub(r"[^a-z0-9]", "", simplify(reference or ""))
    trustworthy = len(ref) >= 8 and not re.search(r"[*•…]|\b[xX]{3,}", reference or "")
    return (f"••••{ref[-4:]}" if len(ref) >= 4 else None, digest(ref) if trustworthy else None)


def payment_record(identifier, *, merchant, day, currency, amount, status, direction, reference, **source):
    masked, reference_key = reference_identity(reference)
    issues = [
        field for field, value in (("amount", amount), ("currency", currency), ("date", day)) if value is None
    ]
    if status == "unknown":
        issues.append("status")
    if direction == "unknown":
        issues.append("direction")
    return {
        "id": identifier,
        "merchant": merchant,
        "date": day,
        "currency": currency,
        "amount": amount,
        "status": status,
        "direction": direction,
        "reference": masked,
        "reference_key": reference_key,
        "issues": issues,
        **source,
    }


def amount_of(raw, currency):
    if not raw:
        return None
    parsed = number(parse_amount(raw, currency))
    if parsed is None or parsed == 0 or (currency and abs(parsed) % units(currency)):
        return None
    return parsed


def extract_record(lines, receipt_id, filename, *, history):
    refs = []
    utrs = []
    dates = []
    states = []
    directions = []
    claims = []
    currencies = []
    names = []
    loose_names = []
    for line in lines:
        original = line["text"].strip()
        text = simplify(original)
        reference = UTR.match(original) or REF.match(original)
        if reference:
            (utrs if text.startswith("utr") else refs).append((reference[1], line))
            continue
        day = source_date(text)
        if day:
            dates.append((day, line))
        transfer = TRANSFER_NAME.match(original)
        if transfer:
            names.append((transfer[1][:120], line))
        state = status_of(text)
        direction = direction_of(text)
        if state != "unknown":
            states.append((state, line))
        if direction != "unknown":
            directions.append((direction, line))
        if declared := re.fullmatch(r"(?:currency|devise)\s*:?\s*([A-Z]{3})", original, re.IGNORECASE):
            code = declared[1].upper()
            if exponent(code) is not None and code != "ALL":
                currencies.append((code, line))
        if (
            history
            and not (day or transfer or state != "unknown" or direction != "unknown")
            and re.match(r"^[\w][\w .&'’()/-]{1,100}$", original)
        ):
            loose_names.append((original, line))
    refs = utrs or refs
    for (code, raw), line in payment_money_claims(lines, history=history):
        if (amount := amount_of(raw, code)) is not None:
            claims.append((abs(amount), line))
            if code:
                currencies.append((code, line))
    amount = one(value for value, _ in claims)
    currency = one(value for value, _ in currencies)
    if amount is not None and currency and amount % units(currency):
        amount = None
    name_candidates = names or (list(payment_names(lines)) if not history else loose_names)
    refs_for_fields = {}
    for field, candidates in (
        ("amount", claims),
        ("currency", currencies),
        ("date", dates),
        ("merchant", name_candidates),
        ("status", states),
        ("direction", directions),
        ("reference", refs),
    ):
        if one(value for value, _ in candidates) is not None and (field != "amount" or amount is not None):
            refs_for_fields[field] = list(dict.fromkeys(line["id"] for _, line in candidates))
    return payment_record(
        f"{receipt_id}:{lines[0]['id']}",
        receipt_id=receipt_id,
        filename=filename,
        page=lines[0]["page"],
        evidence=refs_for_fields,
        csv_row=None,
        merchant=one(value for value, _ in name_candidates),
        day=one(value for value, _ in dates),
        currency=currency,
        amount=rounded(amount, currency)
        if amount is not None and currency
        else str(amount)
        if amount is not None
        else None,
        status=one(value for value, _ in states) or "unknown",
        direction=one(value for value, _ in directions) or "unknown",
        reference=one(value for value, _ in refs),
    )


def extract_document(receipt, document, kind):
    lines = [line for line in receipt.evidence if good_line(line)]
    if kind == "payment":
        record = (
            extract_record(lines, receipt.id, document.name, history=False)
            if lines
            else payment_record(
                f"{receipt.id}:review",
                merchant=None,
                day=None,
                currency=None,
                amount=None,
                status="unknown",
                direction="unknown",
                reference=None,
                receipt_id=receipt.id,
                filename=document.name,
                page=1,
                evidence={},
                csv_row=None,
            )
        )
        return [
            reviewed_payment(
                record, receipt.fields, receipt.result.get("metadata", {}).get("payment_review", {})
            )
        ]
    if kind != "history":
        return []
    blocks = []
    block = []
    for line in lines:
        if source_date(simplify(line["text"])):
            if block:
                blocks.append(block)
            block = [line]
        elif block and line["page"] == block[0]["page"]:
            block.append(line)
    if block:
        blocks.append(block)
    return [extract_record(block, receipt.id, document.name, history=True) for block in blocks[:MAX_ROWS]]


def reviewed_payment(record, fields, classification):
    reviewed = {
        key: field["value"]
        for key, name in (
            ("date", "date"),
            ("amount", "total"),
            ("currency", "currency"),
            ("merchant", "merchant"),
        )
        if (field := fields.get(name, {})).get("source_kind") == "human"
    }
    reviewed.update({key: classification[key] for key in ("direction", "status") if key in classification})
    if "reference" in classification:
        masked, digest_key = reference_identity(classification["reference"])
        reviewed.update(reference=masked, reference_key=digest_key)
    if not reviewed:
        return record
    original = {key: record[key] for key in reviewed if key != "reference_key"}
    record.update(reviewed)
    amount = number(record["amount"])
    code = record["currency"]
    if amount is not None and (not amount or code and abs(amount) % units(code)):
        amount = None
    record["amount"] = (
        rounded(abs(amount), code)
        if code and amount is not None
        else str(abs(amount))
        if amount is not None
        else None
    )
    record["issues"] = [
        issue
        for issue in record["issues"]
        if issue not in ("date", "amount", "currency", "direction", "status")
    ]
    record["issues"].extend(key for key in ("date", "amount", "currency") if not record[key])
    record["issues"].extend(key for key in ("direction", "status") if record[key] == "unknown")
    record["purpose"] = classification.get("purpose")
    record["reviewed_source_readings"] = original
    return record


def csv_payment_rows(body: CSVInput, batch_id: str):
    stream = io.StringIO(body.content.lstrip("\ufeff"), newline="")
    try:
        reader = csv.reader(stream, strict=True)
        headers = next(reader, [])
        rows = list(reader)
    except csv.Error:
        raise ValueError("The CSV contains invalid quoting") from None
    headers = [name.strip() for name in headers]
    if not headers or len(headers) > 32 or "" in headers or len(set(headers)) != len(headers):
        raise ValueError("Use a CSV with 1 to 32 uniquely named columns")
    if not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError(f"Import 1 to {MAX_ROWS} transaction rows at a time")
    mapping = body.columns or {field: name for name in headers if (field := simplify(name)) in CSV_FIELDS}
    if set(mapping.values()) - set(headers) or len(mapping.values()) != len(set(mapping.values())):
        raise ValueError("Map each field to a different CSV column")
    base_currency = body.default_currency.upper() if body.default_currency else None
    if base_currency and exponent(base_currency) is None:
        raise ValueError("Select a valid default ISO currency")
    records = []
    for index, row in enumerate(rows, start=2):
        good_shape = len(row) == len(headers)
        cells = dict(zip(headers, row, strict=True)) if good_shape else {}
        values = {name: cells.get(column, "").strip() for name, column in mapping.items()}
        currency = values.get("currency", "").upper() or base_currency
        currency = currency if exponent(currency) is not None else None
        day = csv_day(values.get("date", ""), body.date_order)
        amount = amount_of(values.get("amount"), currency)
        debit = amount_of(values.get("debit"), currency)
        credit = amount_of(values.get("credit"), currency)
        direction = direction_of(values.get("direction", ""))
        explicit_amount = "amount" in mapping and bool(values.get("amount"))
        has_debits = "debit" in mapping or "credit" in mapping
        conflicts = (debit is not None and credit is not None) or (has_debits and explicit_amount)
        conflicts = conflicts or bool(
            debit is not None and direction == "incoming" or credit is not None and direction == "outgoing"
        )
        if conflicts:
            direction, amount = "unknown", None
        elif debit is not None:
            direction, amount = "outgoing", debit
        elif credit is not None:
            direction, amount = "incoming", credit
        elif amount is not None and body.signed_amount:
            sign_direction = "outgoing" if amount < 0 else "incoming"
            if direction not in ("unknown", sign_direction):
                direction, amount = "unknown", None
                conflicts = True
            else:
                direction = sign_direction
        rec = payment_record(
            f"{batch_id}:{index}",
            filename=body.filename,
            receipt_id=None,
            page=None,
            evidence={},
            csv_row=index,
            day=day,
            merchant=values.get("merchant", "")[:120] or None,
            currency=currency,
            amount=rounded(abs(amount), currency) if amount is not None and currency else None,
            direction=direction,
            status=status_of(values.get("status", "")),
            reference=values.get("reference"),
        )
        if conflicts or not good_shape:
            rec["issues"].append("conflicting_amounts" if conflicts else "column_count")
        records.append(rec)
    return headers, mapping, records


def csv_day(raw, order):
    if order != "unambiguous" and (parts := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", raw)):
        first, second, year = map(int, parts.groups())
        month, day = (second, first) if order == "day_first" else (first, second)
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    return source_date(simplify(raw))


def visible_record(record):
    return {name: value for name, value in record.items() if name != "reference_key"}


def expense_signature(row):
    return [row[k] for k in ("date", "currency", "total", "merchant", "document_kind")]


def payment_key(record):
    if record["reference_key"] and not record["issues"]:
        return ":".join(
            [
                record["reference_key"],
                *(record[k] for k in ("currency", "date", "amount", "direction", "status")),
            ]
        )
    return record["id"]


def merchant_key(name):
    return re.sub(r"[^\w]", "", simplify(name or ""))


def matching_signals(record, expense):
    if (
        record["direction"] != expense["expected_direction"]
        or record["currency"] != expense["currency"]
        or not record["date"]
        or not expense["date"]
    ):
        return []
    days_apart = abs((date.fromisoformat(record["date"]) - date.fromisoformat(expense["date"])).days)
    if (
        days_apart > 7
        or not merchant_key(record["merchant"])
        or merchant_key(record["merchant"]) != merchant_key(expense["merchant"])
    ):
        return []
    magnitude = abs(Decimal(expense["total"]))
    if Decimal(record["amount"]) > magnitude:
        return []
    return [
        "Same merchant",
        "Same currency",
        "Same date" if days_apart == 0 else f"{days_apart} days apart",
        "Exact amount" if Decimal(record["amount"]) == magnitude else "Possible partial payment",
    ]


def reconciliation(session, workspace, raw_rows, ledger_rows, *, details):
    ledger_by_id = {row["id"]: row for row in ledger_rows}
    records = []
    for receipt, document, job in raw_rows:
        row = ledger_by_id[receipt.id]
        if (
            row["document_kind"] not in ("payment", "history")
            or row.get("merchant_payment")
            or job.state in ("queued", "processing")
            or any(candidate["reason"] == "exact" for candidate in row["duplicates"])
        ):
            continue
        records.extend(extract_document(receipt, document, row["document_kind"]))
    for batch in session.scalars(
        select(PaymentImport)
        .where(PaymentImport.workspace_id == workspace.id)
        .order_by(PaymentImport.created)
    ):
        records.extend(batch.rows)
    events = list(
        session.scalars(
            select(PaymentDecision)
            .where(PaymentDecision.workspace_id == workspace.id)
            .order_by(PaymentDecision.revision)
        )
    )
    links, rejects, expenses = {}, set(), {}
    for event in events:
        receipt_id = event.data["receipt_id"]
        pair = (event.payment_key, receipt_id)
        if event.action == "link":
            links[event.payment_key] = event.data
            rejects.discard(pair)
        elif event.action == "unlink":
            links.pop(event.payment_key, None)
        elif event.action == "reject":
            rejects.add(pair)
        elif event.action == "restore":
            rejects.discard(pair)
    for row in ledger_rows:
        total = number(row["total"]) or 0
        direction = (
            "incoming"
            if row["document_kind"] == "refund" and total < 0
            else "outgoing"
            if row["document_kind"] in ("receipt", "invoice") and total > 0
            else None
        )
        if row["inclusion"] in ("verified", "outside_period") and row["financial_ready"] and direction:
            expenses[row["id"]] = {
                **{key: row[key] for key in ("id", "date", "merchant", "currency", "total", "inclusion")},
                "signature": expense_signature(row),
                "expected_direction": direction,
            }
    buckets = defaultdict(list)
    by_reference = defaultdict(set)
    for record in records:
        key = payment_key(record)
        buckets[key].append(record)
        if (
            record["reference_key"]
            and not record["issues"]
            and record["status"] in ("successful", "refunded")
        ):
            by_reference[record["reference_key"]].add(key)
    payments, allocation = [], defaultdict(Decimal)
    for key, sources in buckets.items():
        primary = sources[0]
        linked = links.get(key)
        ref_conflict = len(by_reference.get(primary["reference_key"], ())) > 1
        eligible = (
            not ref_conflict
            and not primary["issues"]
            and primary.get("purpose") != "personal_transfer"
            and (primary["status"], primary["direction"])
            in (("successful", "outgoing"), ("refunded", "incoming"))
        )
        matched = expenses.get(linked["receipt_id"]) if linked else None
        active = eligible and matched and linked["signature"] == matched["signature"]
        if active:
            allocation[matched["id"]] += Decimal(primary["amount"])
        options = []
        if details and eligible and not linked:
            for expense in expenses.values():
                if signals := matching_signals(primary, expense):
                    options.append(
                        {
                            "receipt_id": expense["id"],
                            "signals": signals,
                            "rejected": (key, expense["id"]) in rejects,
                        }
                    )
            options.sort(
                key=lambda item: (
                    -len(item["signals"]),
                    "Exact amount" not in item["signals"],
                    "Same date" not in item["signals"],
                    item["receipt_id"],
                )
            )
        state = "linked" if active else "stale" if linked else "unmatched" if eligible else "held"
        payments.append(
            {
                **visible_record(primary),
                "key": key,
                "eligible": eligible,
                "state": state,
                "issues": [*primary["issues"], *(["conflicting_reference"] if ref_conflict else [])],
                "sources": [visible_record(record) for record in sources],
                "linked_receipt_id": linked["receipt_id"] if linked else None,
                "suggestions": options[:10],
            }
        )
    for expense in expenses.values():
        paid = allocation[expense["id"]]
        expense["paid"] = rounded(paid, expense["currency"])
        expense["due"] = rounded(max(abs(Decimal(expense["total"])) - paid, Decimal(0)), expense["currency"])
        expense["payment_state"] = (
            "reconciled" if Decimal(expense["due"]) == 0 else "partial" if paid else "unconfirmed"
        )
    return {
        "revision": events[-1].revision if events else 0,
        "expenses": list(expenses.values()),
        "payments": payments,
        "audit": [
            {
                "revision": event.revision,
                "action": event.action,
                "receipt_id": event.data["receipt_id"],
                "created": event.created,
            }
            for event in reversed(events[-25:])
        ],
    }


def public_reconciliation(view):
    return {
        **view,
        "expenses": [
            {key: value for key, value in expense.items() if key != "signature"}
            for expense in view["expenses"]
        ],
        "payments": [
            {key: value for key, value in payment.items() if key != "key"} for payment in view["payments"]
        ],
    }
