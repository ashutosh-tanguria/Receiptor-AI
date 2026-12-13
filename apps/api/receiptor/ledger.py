import csv
import hashlib
import io
import json
import re
from decimal import Decimal

from sqlalchemy import select

from .analytics import dashboard_data, reporting_tax
from .db import Document, FXRow, Job, Receipt, Workspace
from .evidence import source_payment_kind
from .finance import financial_view, merchant_payment, rounded
from .fx import convert, fx_key, identity
from .payments import extract_document, reconciliation
from .schema import number

POLICY = "receiptor-7"
TOTALS = (
    "verified",
    "provisional",
    "unknown",
    "fx_pending",
    "possible_duplicate",
    "excluded",
    "processing",
    "outside_period",
    "payment_held",
)


def rows_for(session, workspace_id: str):
    return session.execute(
        select(Receipt, Document, Job)
        .join(Document, Receipt.document_id == Document.id)
        .join(Job, Job.receipt_id == Receipt.id)
        .where(
            Receipt.workspace_id == workspace_id,
            Document.workspace_id == workspace_id,
            Job.workspace_id == workspace_id,
        )
        .order_by(Receipt.created, Receipt.id)
    ).all()


def value(receipt: Receipt, field: str) -> str | None:
    return receipt.fields.get(field, {}).get("value")


def key(value: str | None) -> str:
    return re.sub(r"[^\w]", "", value.casefold()) if value else ""


HELD = {"payment", "history", "order_confirmation"}


def document_kind(row: Receipt) -> str | None:
    metadata = row.result.get("metadata", {})
    return (
        source_payment_kind(row.evidence)
        or metadata.get("reviewed_document_kind")
        or metadata.get("document_kind")
    )


def like(receipt: Receipt, previous: Receipt) -> str | None:
    a = [value(receipt, field) for field in ("merchant", "date", "currency", "total", "invoice_number")]
    b = [value(previous, field) for field in ("merchant", "date", "currency", "total", "invoice_number")]
    if a[2] != b[2] or not a[2] or not a[0] or key(a[0]) != key(b[0]):
        return None
    if a[-1] and b[-1]:
        if key(a[-1]) != key(b[-1]):
            return None
        return "invoice" if not all((a[1], b[1])) or a[1] == b[1] else None
    if a[1] and a[1] == b[1] and a[3] is not None and number(a[3]) == number(b[3]):
        return "same_claims"
    return None


def duplicate_signature(reason: str, receipt: Receipt, previous: Receipt) -> list:
    if reason == "exact":
        return [reason]
    return [
        reason,
        *[
            value(row, field)
            for row in (receipt, previous)
            for field in ("merchant", "date", "currency", "total", "invoice_number")
        ],
    ]


def duplicate_candidates(rows, kinds=None) -> dict[str, list[dict]]:
    previous = []
    result = {}
    for receipt, document, _ in rows:
        kind = kinds[receipt.id] if kinds is not None else document_kind(receipt)
        paid = merchant_payment(receipt.result.get("metadata", {}))
        held = kind in HELD and not paid
        records = extract_document(receipt, document, kind) if paid else []
        reference = records[0]["reference_key"] if records else None
        candidates = []
        for other, source, other_held, other_reference in previous:
            reason = (
                "exact"
                if document.sha256 == source.sha256
                else "payment_reference"
                if reference
                and reference == other_reference
                and value(receipt, "currency") == value(other, "currency")
                else (None if held or other_held else like(receipt, other))
            )
            if not reason:
                continue
            signature = duplicate_signature(reason, receipt, other)
            existing = receipt.decisions.get(other.id, {})
            same_decision = existing.get("signature") == signature
            action = existing.get("action") if same_decision else None
            # An exact file always references the earliest source, so copies cannot exclude each other.
            if reason == "exact" and any(item["reason"] == "exact" for item in candidates):
                continue
            candidates.append(
                {
                    "receipt_id": other.id,
                    "filename": source.name,
                    "reason": reason,
                    "decision": action,
                    "signature": signature,
                }
            )
        result[receipt.id] = candidates
        previous.append((receipt, document, held, reference))
    return result


def needed_rate(receipt: Receipt, workspace: Workspace) -> tuple[str, str, str] | None:
    total, base, date_value = (value(receipt, field) for field in ("total", "currency", "date"))
    if total is not None and base and date_value:
        return base, workspace.currency, date_value
    return None


def make_snapshot(session, workspace: Workspace, *, include_reconciliation=False) -> dict:
    rows = rows_for(session, workspace.id)
    kinds = {receipt.id: document_kind(receipt) for receipt, _, _ in rows}
    duplicates = duplicate_candidates(rows, kinds)
    pairs = {receipt.id: pair for receipt, _, _ in rows if (pair := needed_rate(receipt, workspace))}
    keys = [fx_key(*pair) for pair in pairs.values() if pair[0] != pair[1]]
    rates = {}
    if keys:
        rates = {
            rate.cache_key: rate.observation
            for rate in session.scalars(select(FXRow).where(FXRow.cache_key.in_(keys)))
        }
    counts = dict.fromkeys(TOTALS, 0)
    arithmetic_total = {"verified": Decimal(0), "provisional": Decimal(0), "refunds": Decimal(0)}
    result = []
    for receipt, document, job in rows:
        saved_job_state = receipt.result.get("reprocess_previous_job", job.state)
        total = value(receipt, "total")
        date_value = value(receipt, "date")
        candidate = duplicates[receipt.id]
        pair = pairs.get(receipt.id)
        rate = (
            (identity(pair[0], pair[2]) if pair[0] == pair[1] else rates.get(fx_key(*pair))) if pair else None
        )
        fields, financial = financial_view(receipt.fields, receipt.result, receipt.evidence)
        flags = financial.get("flags", [])
        kind = kinds[receipt.id] or financial.get("metadata", {}).get("document_kind")
        paid = merchant_payment(financial.get("metadata", {}))
        duplicate = any(
            c["decision"] == "confirm" or c["reason"] in ("exact", "payment_reference") for c in candidate
        )
        financial_ready = (
            not flags
            and not duplicate
            and not any(c["decision"] is None for c in candidate)
            and (saved_job_state == "done" or receipt.result.get("human_reviewed"))
        )
        out = bool(
            date_value
            and (
                workspace.period_start
                and date_value < workspace.period_start
                or workspace.period_end
                and date_value > workspace.period_end
            )
        )
        if out:
            status = "outside_period"
        elif duplicate:
            status = "excluded"
        elif saved_job_state in ("queued", "processing"):
            status = "processing"
        elif kind in HELD and not paid or "REFUND_DIRECTION_REVIEW" in flags:
            status = "payment_held"
        elif any(c["decision"] is None for c in candidate):
            status = "possible_duplicate"
        elif total is None or pair is None:
            status = "unknown"
        elif not rate:
            status = "fx_pending"
        elif flags or (saved_job_state != "done" and not receipt.result.get("human_reviewed")):
            status = "provisional"
        else:
            status = "verified"
        if rate and status != "processing":
            converted = convert(total, rate)
        else:
            converted = None
        if status in ("verified", "provisional") and converted is not None:
            arithmetic_total[status] += Decimal(converted)
        if status == "verified" and Decimal(converted) < 0:
            arithmetic_total["refunds"] += Decimal(converted)
        counts[status] += 1
        tax = financial.get("tax_summary", {})
        tax_amount, tax_parts = reporting_tax(tax, total, rate) if status == "verified" else (None, {})
        result.append(
            {
                "id": receipt.id,
                "filename": document.name,
                "pages": document.pages,
                "revision": receipt.revision,
                "merchant": value(receipt, "merchant"),
                "document_kind": kind,
                "merchant_payment": paid,
                "source_type": "manual" if receipt.result.get("source") == "manual" else "document",
                "extraction_source": receipt.result.get("source"),
                "financial_ready": bool(financial_ready),
                "date": date_value,
                "currency": value(receipt, "currency"),
                "total": total,
                "tax": tax.get("printed", fields.get("tax", {}).get("value")),
                "reviewed_tax": tax.get("reviewed"),
                "derived_tax": tax.get("derived"),
                "tax_evidence": tax.get("status", "unknown"),
                "tax_type": tax.get("printed_type"),
                "converted_tax": tax_amount,
                "converted_tax_parts": tax_parts,
                "category": value(receipt, "category"),
                "converted": converted,
                "inclusion": status,
                "arithmetic": financial.get("arithmetic"),
                "fx": rate,
                "flags": flags,
                "duplicates": candidate,
                "job": {
                    "id": job.id,
                    "state": job.state,
                    "attempt": job.attempt,
                    "progress": job.progress,
                    "error": job.error,
                },
            }
        )
    linked = reconciliation(session, workspace, rows, result, details=include_reconciliation)
    by_expense = {expense["id"]: expense for expense in linked["expenses"]}
    payment_reviews = {}
    reviewed_payments = set()
    linked_sources = set()
    for payment in linked["payments"]:
        for source in payment["sources"]:
            if receipt_id := source.get("receipt_id"):
                if source.get("reviewed_source_readings"):
                    reviewed_payments.add(receipt_id)
                if payment["state"] == "linked":
                    linked_sources.add(receipt_id)
                payment_reviews[receipt_id] = (
                    payment_reviews.get(receipt_id, False)
                    or bool(source["issues"])
                    or "conflicting_reference" in payment["issues"]
                    or payment["state"] == "stale"
                )
    for row in result:
        expense = by_expense.get(row["id"], {})
        row.update({field: expense.get(field) for field in ("paid", "due", "payment_state")})
        payment_review = payment_reviews.get(row["id"], True) or any(
            flag in ("CONFLICT_TOTAL", "CONFLICT_CURRENCY", "CONFLICT_DATE") for flag in row["flags"]
        )
        if row["document_kind"] in ("payment", "history") and row["inclusion"] == "payment_held":
            row["payment_evidence"] = (
                "review" if payment_review else "reviewed" if row["id"] in reviewed_payments else "supported"
            )
            if not payment_review and row["document_kind"] == "history":
                row["flags"] = []
            elif row["id"] in linked_sources:
                row["flags"] = [flag for flag in row["flags"] if flag != "PAYMENT_PURPOSE_REVIEW"]
        row["needs_review"] = (
            row["inclusion"] in ("unknown", "provisional", "possible_duplicate", "fx_pending")
            or row["inclusion"] == "payment_held"
            and (bool(row["flags"]) or row.get("payment_evidence") not in ("supported", "reviewed"))
            or row["inclusion"] == "verified"
            and row["tax_evidence"] in ("conflict", "partial")
        )
    snapshot = snapshot_result(workspace, result, counts, arithmetic_total)
    snapshot["reconciliation_summary"] = {
        "reconciled": sum(
            row["inclusion"] == "verified" and row["payment_state"] == "reconciled" for row in result
        ),
        "unmatched": sum(payment["state"] == "unmatched" for payment in linked["payments"]),
        "held": sum(payment["state"] in ("held", "stale") for payment in linked["payments"]),
    }
    if include_reconciliation:
        snapshot["reconciliation"] = linked
    critical = [
        receipt.fields.get(name, {})
        for receipt, _, job in rows
        if job.state not in ("queued", "processing")
        for name in ("merchant", "date", "currency", "total")
    ]
    snapshot["evidence_counts"] = {
        "evaluated": len(critical),
        "source_backed": sum(field.get("status") == "supported" for field in critical),
        "human_confirmed": sum(field.get("status") == "confirmed" for field in critical),
    }
    return snapshot


def snapshot_result(workspace: Workspace, rows: list[dict], counts: dict, arithmetic_total: dict) -> dict:
    scoped = {
        "currency": workspace.currency,
        "period_start": workspace.period_start,
        "period_end": workspace.period_end,
        "policy": POLICY,
        "workspace": workspace.id,
    }
    fingerprint_data = {
        **scoped,
        "rows": [
            [
                r["id"],
                r["revision"],
                r["inclusion"],
                r["total"],
                r["converted"],
                r["tax"],
                r["reviewed_tax"],
                r["converted_tax_parts"],
                r["paid"],
                r["payment_state"],
                r["fx"]["id"] if r["fx"] else None,
            ]
            for r in rows
        ],
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    by_category: dict[str, Decimal] = {}
    by_date: dict[str, Decimal] = {}
    for row in rows:
        if row["inclusion"] != "verified":
            continue
        amount = Decimal(row["converted"])
        for grouped, label in ((by_category, row["category"] or "Uncategorized"), (by_date, row["date"])):
            grouped[label] = grouped.get(label, Decimal(0)) + amount
    series = {
        "categories": [
            {"label": key, "amount": rounded(amount, workspace.currency)}
            for key, amount in sorted(by_category.items(), key=lambda item: -abs(item[1]))
        ],
        "dates": [
            {"label": key, "amount": rounded(amount, workspace.currency)}
            for key, amount in sorted(by_date.items())
        ],
    }
    return {
        **scoped,
        "rows": rows,
        "counts": counts,
        "series": series,
        "dashboard": dashboard_data(rows, workspace.currency),
        "fingerprint": fingerprint,
        "totals": {key: rounded(amount, workspace.currency) for key, amount in arithmetic_total.items()},
    }


def csv_text(value) -> str:
    if value is None:
        return ""
    text = str(value)
    return (
        "'" + text
        if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@"))
        else text
    )


def render_csv(snapshot: dict) -> str:
    buffer = io.StringIO(newline="")
    output = csv.writer(buffer)
    output.writerow(
        [
            "receipt_id",
            "filename",
            "merchant",
            "date",
            "category",
            "original_currency",
            "original_total",
            "tax",
            "report_currency",
            "converted_claim",
            "verified_contribution",
            "provisional_contribution",
            "inclusion",
            "fx_rate",
            "fx_date",
            "flags",
            "fingerprint",
            "period_start",
            "period_end",
            "arithmetic_check",
            "fx_requested_date",
            "fx_source",
            "fx_fetched_at",
            "fx_providers",
            "duplicate_sources",
            "derived_tax",
            "reviewed_tax",
            "tax_evidence",
            "verified_tax_contribution",
            "verified_tax_breakdown",
            "document_kind",
            "payment_state",
            "linked_payment_original_currency",
            "unlinked_balance_original_currency",
        ]
    )
    for row in snapshot["rows"]:
        fx = row["fx"] or {}
        output.writerow(
            [
                row["id"],
                csv_text(row["filename"]),
                csv_text(row["merchant"]),
                row["date"],
                row["category"],
                row["currency"],
                row["total"],
                row["tax"],
                snapshot["currency"],
                row["converted"],
                row["converted"] if row["inclusion"] == "verified" else None,
                row["converted"] if row["inclusion"] == "provisional" else None,
                row["inclusion"],
                fx.get("rate"),
                fx.get("observed_date"),
                "|".join(row["flags"]),
                snapshot["fingerprint"],
                snapshot["period_start"],
                snapshot["period_end"],
                row.get("arithmetic"),
                fx.get("requested_date"),
                csv_text(fx.get("source")),
                fx.get("fetched_at"),
                csv_text(
                    "|".join(
                        item["key"]
                        for item in fx.get("providers", [])
                        if isinstance(item, dict) and isinstance(item.get("key"), str)
                    )
                ),
                "|".join(item["receipt_id"] for item in row.get("duplicates", [])),
                row["derived_tax"],
                row["reviewed_tax"],
                row["tax_evidence"],
                row["converted_tax"],
                json.dumps(row["converted_tax_parts"], sort_keys=True)
                if row["converted_tax_parts"]
                else None,
                row.get("document_kind"),
                row.get("payment_state"),
                row.get("paid"),
                row.get("due"),
            ]
        )
    return buffer.getvalue()
