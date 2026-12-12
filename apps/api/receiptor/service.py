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
    TelegramPairing,
    TelegramUpdate,
    Workspace,
    timestamp,
)
from .documents import DocumentError, clean_filename, inspect_document, prepare
from .fx import RETRY_DELAYS, fx_key, resolve_fx
from .ledger import needed_rate
from .pipeline import DocumentRuntime, build_graph
from .providers import ProviderPool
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


class Service:
    def __init__(self, settings: Settings, db: Database, providers: ProviderPool, storage):
        self.settings, self.db, self.providers, self.storage = settings, db, providers, storage
        self.stop = threading.Event()
        self.wake = threading.Event()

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
                },
                context=document_runtime,
            )
            if result["lines"]:
                state = "retryable" if result.get("provider_error") else "done"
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
                        },
                    )
                )
                job.state = "failed" if state == "retryable" and job.attempt >= JOB_ATTEMPTS else state
                job.error, job.claim_token, job.progress = error, None, "saved"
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

    def cleanup(self):
        now = datetime.now(UTC)
        cutoff = (now - timedelta(days=10)).isoformat()
        with self.db.session(write=True) as session:
            epoch = int(now.timestamp())
            session.execute(delete(Counter).where(Counter.expires < epoch))
            session.execute(delete(TelegramPairing).where(TelegramPairing.expires < epoch))
            session.execute(delete(TelegramUpdate).where(TelegramUpdate.expires < epoch))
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

    def run(self):
        next_cleanup = next_fx = 0.0
        while not self.stop.is_set():
            try:
                if time.monotonic() >= next_cleanup:
                    next_cleanup = time.monotonic() + 30
                    self.cleanup()
                job = self.db.claim()
                if job:
                    self.process(*job)
                    continue
                if time.monotonic() >= next_fx:
                    next_fx = time.monotonic() + 4
                    if self.catch_up_fx():
                        continue
            except Exception as exc:  # noqa: BLE001 - keep the durable worker alive
                LOG.warning("Background poll paused (%s)", type(exc).__name__)
            self.wake.wait(1.5)
            self.wake.clear()


def configured_demo_files() -> list[tuple[str, bytes]]:
    root = Path(DEMO_ROOT)
    return [(name, (root / name).read_bytes()) for name in DEMO_FILES if (root / name).is_file()]


def make_preview(blob: SourceBlob, document: Document, page: int):
    return next((item for item in prepare(blob.data, document.mime) if item.index == page), None)
