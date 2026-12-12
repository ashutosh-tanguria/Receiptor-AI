import hashlib
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import delete, func, select

from .config import ROOT, Settings
from .db import (
    JOB_ATTEMPTS,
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
from .fx import RETRY_DELAYS, fx_key, resolve_fx
from .ledger import POLICY, document_kind, make_snapshot, needed_rate
from .notifications import enqueue_notification, receipt_summary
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
        and any(receipt.fields.get(key, {}).get("value") is None for key in ("total", "currency"))
        and all(field.get("source_kind") != "human" for field in receipt.fields.values())
    )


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
        results, accepted = [], []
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
                    if not manual:
                        accepted.append((receipt.id, job.id, name))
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
        if accepted:
            receipt_id, job_id, filename = accepted[0]
            label = filename if len(accepted) == 1 else f"{len(accepted)} documents"
            self.notify(
                session,
                owner.id,
                f"upload:{job_id}",
                "uploads",
                f"Upload received · {label} · queued",
                receipt_id=receipt_id if len(accepted) == 1 else None,
                section="Inbox",
            )
        return results

    def notify(self, session, workspace_id, event_id, channel, message, **target):
        if self.settings.telegram_enabled:
            enqueue_notification(self.db, session, workspace_id, event_id, channel, message, **target)

    def _notify_processing(self, session, workspace, receipt, document, job):
        session.flush()
        snapshot = make_snapshot(session, workspace)
        row = next(row for row in snapshot["rows"] if row["id"] == receipt.id)
        key = f"job:{job.id}:{job.attempt}"
        target = {"receipt_id": receipt.id}
        label = receipt_summary(row)
        inclusion = row["inclusion"]
        exact_duplicate = any(candidate["reason"] == "exact" for candidate in row["duplicates"])
        evidence = {field: receipt.fields[field]["evidence_ref"] for field in CORE}
        verified_source = row["financial_ready"] and all(evidence.values())
        record = None
        if row["document_kind"] in ("payment", "history") and not exact_duplicate:
            records = extract_document(receipt, document, row["document_kind"])
            if row["document_kind"] == "payment" and records:
                record = records[0]
                if record["currency"] and record["amount"]:
                    label = receipt_summary(
                        {
                            "merchant": record["merchant"],
                            "filename": document.name,
                            "currency": record["currency"],
                            "total": record["amount"],
                        }
                    )
                label += f" · {record['direction']} · {record['status']}"
            payment_verified = bool(
                records
                and row.get("payment_evidence") == "supported"
                and all(
                    not payment["issues"]
                    and payment["status"] in ("successful", "refunded")
                    and (
                        row["document_kind"] == "history"
                        or all(evidence[field] for field in ("total", "currency", "date"))
                    )
                    for payment in records
                )
            )
            if payment_verified:
                self._audit_automatic(
                    session,
                    receipt,
                    [
                        "Amount, currency, date, direction and status matched the source.",
                        "Payment evidence stays outside outgoing spending.",
                    ],
                    {payment["id"]: payment["evidence"] for payment in records},
                )
                self.notify(
                    session,
                    workspace.id,
                    f"{key}:verified",
                    "financial",
                    f"Payment evidence verified · {label} · outside spending",
                    **target,
                )
            elif row.get("payment_evidence") == "review":
                self.notify(
                    session,
                    workspace.id,
                    f"{key}:review",
                    "review",
                    f"Payment evidence needs review · {label}",
                    **target,
                )
        if job.error:
            code = job.error.replace("_", " ")
            outcome = "Source extraction saved" if job.state == "done" else f"Processing {job.state}"
            self.notify(
                session,
                workspace.id,
                f"{key}:failure",
                "processing",
                f"{outcome} · {label} · provider or document issue ({code})",
                **target,
            )
        else:
            self.notify(
                session,
                workspace.id,
                f"{key}:complete",
                "processing",
                f"Processing completed · {label}",
                **target,
            )
        if exact_duplicate:
            self.notify(
                session,
                workspace.id,
                f"{key}:duplicate",
                "financial",
                f"Duplicate excluded · {label}",
                **target,
            )
        elif verified_source and row["fx"]:
            self.record_automatic_receipt(session, receipt, row)
        elif inclusion in ("provisional", "unknown", "possible_duplicate", "fx_pending") or (
            row["document_kind"] not in ("payment", "history", "order_confirmation") and row["flags"]
        ):
            reasons = {
                "fx_pending": "historical rate pending",
                "possible_duplicate": "possible duplicate",
            }
            reason = reasons.get(inclusion) or ", ".join(
                flag.lower().replace("_", " ") for flag in row["flags"][:3]
            )
            self.notify(
                session,
                workspace.id,
                f"{key}:review",
                "review",
                f"Review required · {label}" + (f" · {reason}" if reason else ""),
                **target,
            )
        if verified_source and not row["fx"]:
            receipt.result = {**receipt.result, "awaiting_automatic_fx": True}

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

    def record_automatic_receipt(self, session, receipt, row, *, notify=True):
        reasons = [
            "Merchant, date, total and currency matched independent document evidence.",
            "Printed arithmetic reconciled."
            if row["arithmetic"] == "pass"
            else "The printed total had no detected financial conflict. A complete arithmetic breakdown was unavailable.",
            "Duplicate checks and historical FX requirements passed.",
        ]
        self._audit_automatic(
            session, receipt, reasons, {field: receipt.fields[field]["evidence_ref"] for field in CORE}
        )
        if not notify:
            return
        category = receipt.fields.get("category", {})
        label = (
            "Uncategorized" if not category.get("value") else f"{category['value'].capitalize()} (inferred)"
        )
        event_id = f"receipt:{receipt.id}:{receipt.revision}"
        suffix = " · outside reporting period" if row["inclusion"] == "outside_period" else ""
        tax = row["tax_evidence"].replace("_", " ")
        self.notify(
            session,
            receipt.workspace_id,
            f"{event_id}:verified",
            "financial",
            f"Automatically verified · {receipt_summary(row)} · {label} · tax {tax}{suffix}",
            receipt_id=receipt.id,
        )
        if row["document_kind"] == "refund":
            self.notify(
                session,
                receipt.workspace_id,
                f"{event_id}:refund",
                "financial",
                f"Refund recorded · {receipt_summary(row)}{suffix}",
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
                    "ocr_only": bool(receipt.result.get("reread_saved_payment")),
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
                next_revision = current.revision + 1
                current.revision = next_revision
                current.fields = {
                    name: dict(field, revision=next_revision) for name, field in result["fields"].items()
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
                        kind="processed",
                        revision=next_revision,
                        data={
                            "source": result["source"],
                            "state": state,
                            "processing_error": error,
                            "verification_error": result.get("verification_error"),
                            "targeted_verification_attempted": result.get("verified_call", False),
                        },
                    )
                )
                job.state = "failed" if state == "retryable" and job.attempt >= JOB_ATTEMPTS else state
                job.error, job.claim_token, job.progress = error, None, "saved"
                self._notify_processing(session, active, current, document, job)
        except LostClaim:
            return
        except Exception as exc:  # noqa: BLE001 - keep the durable worker alive
            LOG.warning("Job processing paused (%s)", type(exc).__name__)
            with self.db.session(write=True) as session:
                job = self.db.active_job(session, job_id, token)
                if job:
                    job.state = "retryable" if job.attempt < JOB_ATTEMPTS else "failed"
                    job.error = (
                        "private_storage_unavailable"
                        if isinstance(exc, (StorageUnavailable, httpx.HTTPError))
                        else ("document_processing_error")
                    )
                    job.claim_token = None
                    self.notify(
                        session,
                        job.workspace_id,
                        f"job:{job.id}:{job.attempt}:failure",
                        "processing",
                        f"Document processing {job.state} · {job.error.replace('_', ' ')}",
                        receipt_id=job.receipt_id,
                    )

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
                .where(Workspace.deleting | (Workspace.created < cutoff))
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
            candidates = pending | legacy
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
                    accepted = row["financial_ready"] and source_backed
                    result["awaiting_automatic_fx"] = bool(accepted and not row["fx"])
                    if result != receipt.result:
                        receipt.result = result
                    if accepted and row["fx"]:
                        self.record_automatic_receipt(
                            session, receipt, row, notify=not result.get("legacy_category_checked")
                        )

    def run(self):
        next_cleanup = next_fx = next_delivery = next_summary = 0.0
        while not self.stop.is_set():
            try:
                if time.monotonic() >= next_cleanup:
                    next_cleanup = time.monotonic() + 30
                    self.cleanup()
                if self.notifications and time.monotonic() >= next_delivery:
                    now = int(time.time())
                    next_delivery = time.monotonic() + 1.5
                    try:
                        if time.monotonic() >= next_summary:
                            next_summary = time.monotonic() + 30
                            self.notifications.schedule(now)
                        self.notifications.deliver(now)
                    except Exception as exc:  # noqa: BLE001 - delivery cannot stall document processing
                        LOG.warning("Telegram delivery paused (%s)", type(exc).__name__)
                job = self.db.claim(self._notify_job_transition if self.notifications else None)
                if job:
                    if self.notifications:
                        try:
                            self.notifications.deliver()
                        except Exception as exc:  # noqa: BLE001
                            LOG.warning("Telegram delivery paused (%s)", type(exc).__name__)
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
        if job.state == "processing":
            stage, channel, label = "started", "started", "Document processing started"
        else:
            stage, channel, label = (
                "failure",
                "processing",
                "Document processing failed · retry limit reached",
            )
        self.notify(
            session,
            job.workspace_id,
            f"job:{job.id}:{job.attempt}:{stage}",
            channel,
            label,
            receipt_id=job.receipt_id,
        )


def configured_demo_files() -> list[tuple[str, bytes]]:
    root = Path(DEMO_ROOT)
    return [(name, (root / name).read_bytes()) for name in DEMO_FILES if (root / name).is_file()]


def make_preview(blob: SourceBlob, document: Document, page: int):
    return next((item for item in prepare(blob.data, document.mime) if item.index == page), None)
