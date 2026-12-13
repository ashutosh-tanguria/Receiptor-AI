import hashlib
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
from sqlalchemy import delete, func, select

from .config import ROOT, Settings
from .db import (
    JOB_ATTEMPTS,
    AccountWorkspace,
    Audit,
    Counter,
    Database,
    Document,
    FXAttempt,
    FXRow,
    Job,
    Preview,
    Receipt,
    SourceBlob,
    TelegramNotification,
    TelegramPairing,
    TelegramUpdate,
    Workspace,
    timestamp,
)
from .documents import DocumentError, clean_filename, inspect_document, prepare
from .evidence import PAYMENT_REFERENCE_LABEL, simplify, source_payment_kind, source_payment_method
from .finance import finance, financial_view
from .fx import RETRY_DELAYS, fx_key, resolve_fx
from .ledger import POLICY, document_kind, make_snapshot, needed_rate
from .notifications import enqueue_notification, money_text, outcome, receipt_details, review_details
from .payments import extract_document
from .pipeline import DocumentRuntime, build_graph
from .providers import ProviderPool
from .schema import CORE
from .storage import StorageUnavailable

LOG = logging.getLogger("receiptor")
DEMO_FILES = (
    "clean_gst.png",
    "hotel_fr.pdf",
    "usd_subscription.png",
    "mismatch.png",
    "cropped_total.png",
    "duplicate_exact.png",
    "ambiguous.png",
    "refund.png",
    "scan_pdf.pdf",
    "receipt_jp.png",
)
DEMO_ROOT = ROOT / "fixtures" / "samples"


class LostClaim(Exception):
    pass


def legacy_payment_can_reread(receipt, job):
    return (
        job.state == "done"
        and job.attempt < JOB_ATTEMPTS
        and receipt.result.get("verification_policy") != POLICY
        and document_kind(receipt) == "payment"
        and any(receipt.fields.get(key, {}).get("status") != "supported" for key in CORE)
        and all(field.get("source_kind") != "human" for field in receipt.fields.values())
        and not receipt.result.get("metadata", {}).get("payment_review")
    )


def preserve_review(current, fields, metadata, lines):
    old_fields, saved = financial_view(current.fields, current.result, current.evidence)
    old = saved.get("metadata", {})
    retained = {}
    for key, before in old_fields.items():
        # Earlier accepted regions are still evidence from this same original.
        if before.get("source_kind") == "human" or (
            before["status"] == "supported" and fields[key]["status"] in ("missing", "weak")
        ):
            fields[key] = before
            if before.get("evidence_ref"):
                retained[before["evidence_ref"]] = before
    for key in ("reviewed_document_kind", "reviewed_total_kind", "payment_review", "payment_anchor"):
        if key in old:
            metadata[key] = old[key]
    if not source_payment_kind(lines) and metadata.get("reviewed_document_kind"):
        metadata["document_kind"] = metadata["reviewed_document_kind"]
    if metadata.get("reviewed_total_kind"):
        metadata["total_kind"] = metadata["reviewed_total_kind"]
    elif old.get("payment_review") and fields["total"].get("source_kind") == "human":
        metadata["total_kind"] = old["total_kind"]
    parts = list(metadata.get("tax_components", []))
    for prior in old.get("tax_components", []):
        if prior["status"] != "confirmed" and not (
            prior.get("reviewed") or prior.get("original_evidence_ref")
        ):
            continue
        candidates = [
            part for part in parts if part["label"] == prior["label"] and part["page"] == prior["page"]
        ]
        match = next((part for part in candidates if part["id"] == prior["id"]), None)
        if (
            match is None
            and len(candidates) == 1
            and sum(
                part["label"] == prior["label"] and part["page"] == prior["page"]
                for part in old.get("tax_components", [])
            )
            == 1
        ):
            match = candidates[0]
        if match is not None:
            parts[parts.index(match)] = prior
        elif len(parts) < 20:
            parts.append(prior)
        for key in ("evidence_ref", "original_evidence_ref"):
            if prior.get(key):
                retained[prior[key]] = prior
    if parts or "tax_components" in metadata:
        metadata["tax_components"] = parts
    indices = {line["id"] for line in lines}
    return [
        line
        for line in [*current.evidence, *saved.get("review_evidence", [])]
        if line["id"] in retained and line["id"] not in indices
    ]


class Service:
    def __init__(self, settings: Settings, db: Database, providers: ProviderPool, storage):
        self.settings, self.db, self.providers, self.storage = settings, db, providers, storage
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.notifications = None

    def enqueue(
        self, session, owner: Workspace, files: list, request_key: str | None = None, *, manual=None
    ) -> list:
        # Serialize storage admission across workspaces. The lock lives in PostgreSQL or SQLite.
        session.execute(
            self.db.insert(Counter)
            .values(key="storage_admission", count=0, expires=4_102_444_800)
            .on_conflict_do_nothing(index_elements=[Counter.key])
        )
        session.scalar(select(Counter).where(Counter.key == "storage_admission").with_for_update())
        global_bytes, global_count = session.execute(
            select(func.coalesce(func.sum(Document.size), 0), func.count(Document.id))
        ).one()
        total_bytes, count = session.execute(
            select(func.coalesce(func.sum(Document.size), 0), func.count(Document.id)).where(
                Document.workspace_id == owner.id
            )
        ).one()
        existing = {}
        if request_key:
            existing = {
                document.request_key: (document, receipt, job)
                for document, receipt, job in session.execute(
                    select(Document, Receipt, Job)
                    .join(Receipt, Receipt.document_id == Document.id)
                    .join(Job, Job.receipt_id == Receipt.id)
                    .where(Document.workspace_id == owner.id, Document.request_key.is_not(None))
                )
            }
        results = []
        for index, (filename, payload) in enumerate(files):
            name = clean_filename(filename)
            try:
                if isinstance(payload, str):
                    raise DocumentError(payload)
                slot = hashlib.sha256(f"{request_key}:{index}".encode()).hexdigest() if request_key else None
                sha256 = hashlib.sha256(payload).hexdigest()
                if slot in existing:
                    document, receipt, job = existing[slot]
                    if sha256 != document.sha256 or name != document.name:
                        raise DocumentError("This upload key was already used for a different file")
                else:
                    if count >= 100 or total_bytes + len(payload) > self.settings.max_workspace_bytes:
                        raise DocumentError("Workspace storage limit reached")
                    if (
                        global_count >= self.settings.max_global_documents
                        or global_bytes + len(payload) > self.settings.max_global_source_bytes
                    ):
                        raise DocumentError("Service storage limit reached. Try again after cleanup.")
                    mime, pages = (
                        ("application/json", 0)
                        if manual
                        else inspect_document(payload, self.settings.max_pdf_pages)
                    )
                    document = Document(
                        workspace_id=owner.id,
                        name=name,
                        mime=mime,
                        sha256=sha256,
                        pages=pages,
                        size=len(payload),
                        request_key=slot,
                    )
                    session.add(document)
                    session.flush()
                    receipt = Receipt(workspace_id=owner.id, document_id=document.id)
                    if manual:
                        receipt.fields, receipt.result = manual
                        receipt.revision = 1
                    session.add_all([receipt, SourceBlob(document_id=document.id, data=payload)])
                    session.flush()
                    job = Job(workspace_id=owner.id, receipt_id=receipt.id)
                    if manual:
                        job.state, job.progress = "done", "saved"
                        session.add(
                            Audit(
                                workspace_id=owner.id,
                                receipt_id=receipt.id,
                                revision=1,
                                kind="manual_entry",
                                data={"source": "user"},
                            )
                        )
                    session.add(job)
                    session.flush()
                    count += 1
                    total_bytes += len(payload)
                    global_count += 1
                    global_bytes += len(payload)
                results.append(
                    {
                        "name": name,
                        "document_id": document.id,
                        "receipt_id": receipt.id,
                        "job_id": job.id,
                        "state": job.state,
                    }
                )
            except DocumentError as exc:
                results.append({"name": name, "error": str(exc)})
        return results

    def notify(self, session, workspace_id, event_id, channel, message, **target):
        if self.settings.telegram_enabled:
            enqueue_notification(self.db, session, workspace_id, event_id, channel, message, **target)

    def notify_review_transition(self, session, workspace, receipt, previous, *, reprocessed=False):
        session.flush()
        snapshot = make_snapshot(session, workspace)
        row = next(row for row in snapshot["rows"] if row["id"] == receipt.id)
        if previous["inclusion"] != "verified" and row["inclusion"] == "verified":
            self._notify_review_verified(
                session, receipt, row, snapshot, previous["inclusion"], reprocessed=reprocessed
            )
        elif row["inclusion"] == "fx_pending" and row["financial_ready"]:
            receipt.result = {**receipt.result, "reviewed_fx_pending": True, "reprocessed_fx": reprocessed}

    def _notify_review_verified(self, session, receipt, row, snapshot, previous, *, reprocessed=False):
        review = receipt.result.get("metadata", {}).get("payment_review", {})
        details = receipt_details(
            row, category=row["category"] or "Uncategorized", reporting_currency=snapshot["currency"]
        )
        method = review.get("method") or source_payment_method(receipt.evidence)
        details += f"\n💳 Payment method: {method or 'Not shown'}"
        tax = receipt.result.get("tax_summary", {}).get("effective")
        details += f"\n🧾 Tax: {money_text(row['currency'], tax) if tax is not None else 'Not shown'}"
        verification = "Stored original reprocessed" if reprocessed else "User confirmed"
        details += (
            f"\nVerification: {verification}\nPrevious status: {previous.replace('_', ' ').title()}"
            f"\nCurrent status: Verified\n\nTotal verified spending: "
            f"{money_text(snapshot['currency'], snapshot['totals']['verified'])}"
        )
        self.notify(
            session,
            receipt.workspace_id,
            f"verified:{receipt.id}:{receipt.revision}:reviewed",
            "financial",
            outcome("REFUND RECEIVED" if row["document_kind"] == "refund" else "EXPENSE VERIFIED", details),
            receipt_id=receipt.id,
        )

    def _notify_processing(self, session, workspace, receipt, document, job):
        session.flush()
        snapshot = make_snapshot(session, workspace)
        row = next(row for row in snapshot["rows"] if row["id"] == receipt.id)
        event_id = f"job:{job.id}:{job.attempt}:outcome"
        evidence = {field: receipt.fields[field]["evidence_ref"] for field in CORE}
        source_backed = row["financial_ready"] and all(evidence.values())
        kind = row["document_kind"]
        records = extract_document(receipt, document, kind) if kind in ("payment", "history") else []

        if any(candidate["reason"] in ("exact", "payment_reference") for candidate in row["duplicates"]):
            title, channel = "DUPLICATE RECEIPT EXCLUDED", "financial"
            details = receipt_details(row) + "\n\nThis copy was excluded from verified spending."
        elif (
            records
            and not row["needs_review"]
            and row.get("payment_evidence") == "supported"
            and all(
                not payment["issues"] and payment["status"] in ("successful", "refunded", "pending", "failed")
                for payment in records
            )
            and (kind == "history" or all(evidence[field] for field in ("total", "currency", "date")))
        ):
            self._audit_automatic(
                session,
                receipt,
                ["Payment fields matched the source. Payment evidence stays outside outgoing spending."],
                {payment["id"]: payment["evidence"] for payment in records},
            )
            channel = "financial"
            if kind == "payment":
                record = records[0]
                title = (
                    "PAYMENT PENDING"
                    if record["status"] == "pending"
                    else "PAYMENT FAILED"
                    if record["status"] == "failed"
                    else "REFUND RECEIVED"
                    if record["status"] == "refunded" and record["direction"] == "incoming"
                    else "INCOMING PAYMENT RECORDED"
                    if record["direction"] == "incoming"
                    else "PAYMENT EVIDENCE RECORDED"
                )
                details = receipt_details({**record, "total": record["amount"]})
            else:
                title = "PAYMENT HISTORY RECORDED"
                details = f"{len(records)} source-supported transactions"
            details += "\n\nSaved as payment evidence. Outside verified spending. Open Reconciliation to review matches."
        elif source_backed and row["fx"] and not row["needs_review"]:
            self.record_automatic_receipt(session, receipt, row, snapshot=snapshot, event_id=event_id)
            return
        elif job.state in ("failed", "retryable") and not any(evidence.values()):
            self._notify_failure(session, job)
            return
        else:
            if source_backed and row["fx"]:
                self.record_automatic_receipt(session, receipt, row)
            elif source_backed:
                receipt.result = {**receipt.result, "awaiting_automatic_fx": True}
            issues = [issue for record in records for issue in record["issues"]]
            title, channel = "REVIEW REQUIRED", "review"
            details = review_details(row, receipt.fields, issues)
        self.notify(
            session,
            workspace.id,
            event_id,
            channel,
            outcome(title, details),
            receipt_id=receipt.id,
            receipt_label="Review Receipt" if channel == "review" else "View Receipt",
        )

    def _audit_automatic(self, session, receipt, reasons, evidence):
        session.add(
            Audit(
                workspace_id=receipt.workspace_id,
                receipt_id=receipt.id,
                revision=receipt.revision,
                kind="automatic_verification",
                data={"reasons": reasons, "evidence": evidence},
            )
        )

    def record_automatic_receipt(self, session, receipt, row, *, snapshot=None, event_id=None):
        self._audit_automatic(
            session,
            receipt,
            [
                "Merchant, date, total and currency matched independent document evidence.",
                "Printed arithmetic reconciled."
                if row["arithmetic"] == "pass"
                else "The printed total had no detected financial conflict. A complete arithmetic breakdown was unavailable.",
                "Duplicate checks and historical FX requirements passed.",
            ],
            {field: receipt.fields[field]["evidence_ref"] for field in CORE},
        )
        if snapshot is None:
            return
        category = receipt.fields.get("category", {})
        label = (category.get("value") or "Uncategorized").capitalize()
        if category.get("value") and category.get("source_kind") != "human":
            label += " (inferred)"
        details = receipt_details(row, category=label, reporting_currency=snapshot["currency"])
        payment = source_payment_method(receipt.evidence)
        if payment:
            details += f"\n💳 Payment method: {payment}"
        tax = receipt.result.get("tax_summary", {})
        lines = ["\n🧾 Tax Breakdown"]
        for label in ("cgst", "sgst", "igst", "utgst", "gst", "vat", "sales tax", "cess"):
            amounts = [
                Decimal(part["amount"])
                for part in tax.get("components", [])
                if part["label"] == label
                and part.get("status") in ("supported", "confirmed")
                and part.get("amount") is not None
            ]
            if amounts:
                lines.append(f"{label.upper()}: {money_text(row['currency'], format(sum(amounts), 'f'))}")
        effective = tax.get("effective")
        lines += [
            f"Total tax: {money_text(row['currency'], effective) if effective is not None else 'Not established'}"
        ]
        details += "\n" + "\n".join(lines)
        verified = row["inclusion"] == "verified"
        refund = row["document_kind"] == "refund"
        status = (
            (
                "Automatically verified and applied to your expense ledger."
                if refund
                else "Automatically verified and added to your expense ledger."
            )
            if verified
            else "Automatically verified. This record falls outside the workspace reporting period."
        )
        details += (
            f"\n\n🔍 Verification Status\n{status}"
            f"\n\n📊 Total verified spending: {money_text(snapshot['currency'], snapshot['totals']['verified'])}"
        )
        self.notify(
            session,
            receipt.workspace_id,
            event_id,
            "financial",
            outcome("REFUND RECEIVED" if refund else "EXPENSE VERIFIED", details),
            receipt_id=receipt.id,
        )

    def _source(self, job_id: str, token: str):
        with self.db.session(write=True) as session:
            owner_id = session.scalar(select(Job.workspace_id).where(Job.id == job_id))
            workspace = session.scalar(select(Workspace).where(Workspace.id == owner_id).with_for_update())
            if workspace is None or workspace.deleting:
                raise LostClaim()
            job = self.db.active_job(session, job_id, token)
            if not job:
                raise LostClaim()
            receipt = session.get(Receipt, job.receipt_id)
            document = session.get(Document, receipt.document_id)
            file = session.get(SourceBlob, document.id)
            path = f"{workspace.id}/{document.id}"
            if file is not None:
                raw = file.data
                if self.storage.enabled:
                    self.storage.put(path, raw, document.mime)
                    document.remote = True
                    session.delete(file)
            return workspace, receipt, document, raw if file is not None else self.storage.get(path)

    def _progress(self, job_id: str, token: str, step: str):
        with self.db.session(write=True) as session:
            job = self.db.active_job(session, job_id, token)
            if job is None:
                raise LostClaim()
            job.progress = step

    def process(self, job_id: str, token: str):
        try:
            workspace, receipt, document, raw = self._source(job_id, token)
            reprocessing = "reprocess_previous_job" in receipt.result

            def fx(fields):
                amounts = [fields[key]["value"] for key in ("total", "currency", "date")]
                if all(item is not None for item in amounts):
                    resolve_fx(
                        self.db, amounts[1], workspace.currency, amounts[2], self.settings.fx_max_stale_days
                    )

            graph = build_graph(
                self.settings, self.providers, lambda step: self._progress(job_id, token, step), fx
            )
            document_runtime = DocumentRuntime(raw)
            result = graph.invoke(
                {
                    "mime": document.mime,
                    "workspace": workspace.id,
                    "receipt": receipt.id,
                    "demo": workspace.demo,
                    "ocr_only": bool(receipt.result.get("reread_saved_payment"))
                    or (reprocessing and document_kind(receipt) in ("payment", "history")),
                },
                context=document_runtime,
            )
            if result["lines"]:
                state = "retryable" if result.get("provider_error") and result["result"]["review"] else "done"
                error = result.get("provider_error")
            elif result["source"] == "model":
                state, error = "done", None
            else:
                state, error = "retryable", result.get("provider_error") or "no_readable_ocr"
            with self.db.session(write=True) as session:
                active = session.scalar(
                    select(Workspace).where(Workspace.id == workspace.id).with_for_update()
                )
                job = self.db.active_job(session, job_id, token)
                if active is None or active.deleting or job is None:
                    return
                current = session.get(Receipt, receipt.id)
                if current is None or current.revision != receipt.revision:
                    raise LostClaim()
                before = current.result
                previous = None
                audit = {}
                if reprocessing:
                    if not result["lines"] and result["source"] != "model":
                        self._finish_failed_reprocess(session, current, job, error)
                        return
                    previous = next(
                        row for row in make_snapshot(session, active)["rows"] if row["id"] == current.id
                    )
                    audit["prior"] = {
                        "fields": current.fields,
                        "evidence": current.evidence,
                        "result": before,
                    }
                    cached_ids = {
                        (line["page"], line["kind"], line["text"], tuple(line.get("box") or ())): line["id"]
                        for line in current.evidence
                    }
                    remapped = {}
                    for line in result["lines"]:
                        evidence_key = (
                            line["page"],
                            line["kind"],
                            line["text"],
                            tuple(line.get("box") or ()),
                        )
                        if evidence_key in cached_ids:
                            remapped[line["id"]] = cached_ids.pop(evidence_key)
                            line["id"] = remapped[line["id"]]
                    for record in (
                        *result["fields"].values(),
                        *result["metadata"].get("tax_components", []),
                        *result["metadata"].get("line_items", []),
                    ):
                        for key in ("id", "evidence_ref"):
                            if record.get(key) in remapped:
                                record[key] = remapped[record[key]]
                    kind = document_kind(current)
                    if kind == "payment":
                        prior_record = extract_document(current, document, kind)[0]
                        result["metadata"]["payment_anchor"] = prior_record["id"]
                        if source_payment_kind(result["lines"]) != "payment":
                            # A less legible reading cannot demote a known payment to an invoice.
                            self._finish_failed_reprocess(
                                session, current, job, "no_improved_payment_evidence"
                            )
                            return
                        if not any(
                            PAYMENT_REFERENCE_LABEL.match(simplify(line["text"])) for line in result["lines"]
                        ):
                            refs = set(prior_record["evidence"].get("reference", []))
                            result["lines"].extend(line for line in current.evidence if line["id"] in refs)
                    archive = preserve_review(current, result["fields"], result["metadata"], result["lines"])
                    validation = finance(result["fields"], result["metadata"])
                    result["result"] = {
                        **validation,
                        "review": bool(validation["flags"]),
                        "human_reviewed": bool(before.get("human_reviewed") and not validation["flags"]),
                        "review_evidence": archive,
                    }
                    if state == "retryable" and before["reprocess_previous_job"] == "done":
                        state = "done"
                next_revision = current.revision + 1
                current.revision = next_revision
                current.fields = {
                    name: field
                    if field.get("source_kind") == "human"
                    else dict(field, revision=next_revision)
                    for name, field in result["fields"].items()
                }
                current.evidence = result["lines"]
                current.result = {
                    **result["result"],
                    "metadata": result["metadata"],
                    "source": result["source"],
                    "extraction": result["extracted"],
                    "verification_error": result.get("verification_error"),
                    "verification_policy": POLICY,
                }
                session.execute(delete(Preview).where(Preview.document_id == document.id))
                for page in document_runtime.pages:
                    session.add(
                        Preview(
                            document_id=document.id,
                            page=page.index,
                            width=page.width,
                            height=page.height,
                            data=page.image,
                        )
                    )
                session.add(
                    Audit(
                        workspace_id=workspace.id,
                        receipt_id=receipt.id,
                        kind="reprocessed" if reprocessing else "processed",
                        revision=next_revision,
                        data={
                            "source": result["source"],
                            "state": state,
                            "processing_error": error,
                            "verification_error": result.get("verification_error"),
                            "targeted_verification_attempted": result.get("verified_call", False),
                            **audit,
                        },
                    )
                )
                job.state = "failed" if state == "retryable" and job.attempt >= JOB_ATTEMPTS else state
                job.error, job.claim_token, job.progress = error, None, "saved"
                if previous is None:
                    self._notify_processing(session, active, current, document, job)
                else:
                    self.notify_review_transition(session, active, current, previous, reprocessed=True)
        except LostClaim:
            return
        except Exception as exc:  # noqa: BLE001 - keep the durable worker alive
            LOG.warning("Job processing paused (%s)", type(exc).__name__)
            with self.db.session(write=True) as session:
                job = self.db.active_job(session, job_id, token)
                if job:
                    current = session.get(Receipt, job.receipt_id)
                    job.state = "retryable" if job.attempt < JOB_ATTEMPTS else "failed"
                    job.error = (
                        "private_storage_unavailable"
                        if isinstance(exc, (StorageUnavailable, httpx.HTTPError))
                        else ("document_processing_error")
                    )
                    job.claim_token = None
                    if current and "reprocess_previous_job" in current.result:
                        self._finish_failed_reprocess(session, current, job, job.error)
                    else:
                        self._notify_failure(session, job)

    def cleanup(self):
        now = datetime.now(UTC)
        cutoff = (now - timedelta(days=10)).isoformat()
        with self.db.session(write=True) as session:
            epoch = int(now.timestamp())
            session.execute(delete(Counter).where(Counter.expires < epoch))
            session.execute(delete(TelegramPairing).where(TelegramPairing.expires < epoch))
            session.execute(delete(TelegramUpdate).where(TelegramUpdate.expires < epoch))
            session.execute(delete(TelegramNotification).where(TelegramNotification.expires < epoch))
            workspace = session.scalar(
                select(Workspace)
                .where(
                    Workspace.deleting
                    | (
                        (Workspace.created < cutoff)
                        & ~select(AccountWorkspace.workspace_id)
                        .where(AccountWorkspace.workspace_id == Workspace.id)
                        .exists()
                    )
                )
                .order_by(Workspace.created, Workspace.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if not workspace:
                return
            workspace.deleting = True
            owner = workspace.id
        self.erase(owner)

    def erase(self, workspace_id: str):
        with self.db.session(write=True) as session:
            workspace = session.scalar(
                select(Workspace).where(Workspace.id == workspace_id).with_for_update()
            )
            if not workspace or not workspace.deleting:
                return
            ids = session.scalars(select(Document.id).where(Document.workspace_id == workspace_id))
            self.storage.remove([f"{workspace_id}/{document_id}" for document_id in ids])
            session.delete(workspace)

    def catch_up_fx(self) -> bool:
        now = int(time.time())
        with self.db.session() as session:
            rows = session.execute(
                select(Receipt, Workspace)
                .join(Workspace, Workspace.id == Receipt.workspace_id)
                .join(Job, Job.receipt_id == Receipt.id)
                .where(~Workspace.deleting, Job.state.in_(("done", "retryable", "failed")))
                .order_by(Receipt.created.desc())
                .limit(600)
            ).all()
            pairs = {
                fx_key(*pair): pair
                for receipt, workspace in rows
                if (pair := needed_rate(receipt, workspace)) and pair[0] != pair[1]
            }
            if not pairs:
                return False
            known = set(session.scalars(select(FXRow.cache_key).where(FXRow.cache_key.in_(list(pairs)))))
            delayed = set(
                session.scalars(
                    select(FXAttempt.cache_key).where(
                        FXAttempt.cache_key.in_(list(pairs)),
                        (FXAttempt.attempts >= len(RETRY_DELAYS)) | (FXAttempt.next_at > now),
                    )
                )
            )
            today = timestamp()[:10]
            missing = next(
                (
                    pair
                    for key, pair in pairs.items()
                    if key not in known and key not in delayed and pair[2] <= today
                ),
                None,
            )
        if missing:
            resolve_fx(self.db, *missing, self.settings.fx_max_stale_days)
        return missing is not None

    def finalize_verifications(self):
        with self.db.session(write=True) as session:
            pending = Receipt.result["awaiting_automatic_fx"].as_boolean().is_(True)
            legacy = Receipt.result["flags"].as_string().contains("MISSING_CATEGORY") & (
                Receipt.result["legacy_category_checked"].as_boolean().is_not(True)
            )
            reviewed = Receipt.result["reviewed_fx_pending"].as_boolean().is_(True)
            candidates = pending | legacy | reviewed
            workspace_ids = session.scalars(select(Receipt.workspace_id).where(candidates).distinct()).all()
            for workspace_id in workspace_ids:
                workspace = session.scalar(
                    select(Workspace)
                    .where(Workspace.id == workspace_id, ~Workspace.deleting)
                    .with_for_update(skip_locked=True)
                )
                if not workspace:
                    continue
                snapshot = make_snapshot(session, workspace)
                rows = {row["id"]: row for row in snapshot["rows"]}
                for receipt in session.scalars(
                    select(Receipt).where(Receipt.workspace_id == workspace_id, candidates)
                ):
                    row = rows[receipt.id]
                    result = dict(receipt.result)
                    if "MISSING_CATEGORY" in result.get("flags", []):
                        result["legacy_category_checked"] = True
                    source_backed = all(
                        (field := receipt.fields.get(key, {})).get("status") == "supported"
                        and field.get("evidence_ref")
                        for key in CORE
                    )
                    was_pending = result.get("awaiting_automatic_fx")
                    accepted = row["financial_ready"] and source_backed and not result.get("human_reviewed")
                    result["awaiting_automatic_fx"] = bool(accepted and not row["fx"])
                    if result.get("reviewed_fx_pending") and row["inclusion"] != "fx_pending":
                        result["reviewed_fx_pending"] = False
                        if row["inclusion"] == "verified":
                            self._notify_review_verified(
                                session,
                                receipt,
                                row,
                                snapshot,
                                "fx_pending",
                                reprocessed=result.pop("reprocessed_fx", False),
                            )
                    if result != receipt.result:
                        receipt.result = result
                    if accepted and row["fx"]:
                        self.record_automatic_receipt(
                            session,
                            receipt,
                            row,
                            snapshot=snapshot if was_pending and row["inclusion"] == "verified" else None,
                            event_id=f"verified:{receipt.id}:{receipt.revision}:fx",
                        )

    def run(self):
        next_cleanup = next_fx = 0.0
        while not self.stop.is_set():
            try:
                if time.monotonic() >= next_cleanup:
                    next_cleanup = time.monotonic() + 30
                    self.cleanup()
                job = self.db.claim(self._notify_job_transition)
                if job:
                    self.process(*job)
                    continue
                if time.monotonic() >= next_fx:
                    next_fx = time.monotonic() + 4
                    self.catch_up_fx()
                    self.finalize_verifications()
            except Exception as exc:  # noqa: BLE001 - keep the durable worker alive
                LOG.warning("Background poll paused (%s)", type(exc).__name__)
            self.wake.wait(1.5)
            self.wake.clear()

    def _notify_job_transition(self, session, job):
        if job.state == "failed":
            current = session.get(Receipt, job.receipt_id)
            if current and "reprocess_previous_job" in current.result:
                self._finish_failed_reprocess(session, current, job, job.error)
            else:
                self._notify_failure(session, job)

    def _finish_failed_reprocess(self, session, receipt, job, error):
        saved = dict(receipt.result)
        job.state = saved.pop("reprocess_previous_job")
        job.error = error
        job.claim_token = None
        job.progress = "saved"
        receipt.result = saved
        receipt.revision += 1
        session.add(
            Audit(
                workspace_id=receipt.workspace_id,
                receipt_id=receipt.id,
                revision=receipt.revision,
                kind="reprocessing_failed",
                data={"processing_error": error},
            )
        )

    def _notify_failure(self, session, job):
        reason = {
            "private_storage_unavailable": "Private storage was temporarily unavailable.",
            "no_readable_ocr": "The source text could not be read.",
            "lease_expired": "Processing was interrupted and the retry limit was reached.",
        }.get(job.error, "The available extraction routes could not read this source.")
        retry = (
            "Open the receipt and select Retry processing. If text is unclear, upload a sharper original or PDF."
            if job.state == "retryable"
            else "Upload a sharper original or PDF, or enter the expense manually from the workspace."
        )
        self.notify(
            session,
            job.workspace_id,
            f"job:{job.id}:{job.attempt}:outcome",
            "processing",
            outcome("PROCESSING FAILED", f"{reason}\n{retry}\n\nOutside verified spending."),
            receipt_id=job.receipt_id,
        )


def configured_demo_files() -> list[tuple[str, bytes]]:
    root = Path(DEMO_ROOT)
    return [(name, (root / name).read_bytes()) for name in DEMO_FILES if (root / name).is_file()]


def make_preview(blob: SourceBlob, document: Document, page: int):
    return next((item for item in prepare(blob.data, document.mime) if item.index == page), None)
