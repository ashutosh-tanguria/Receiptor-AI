import json
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from os import getenv
from typing import Annotated
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select, text
from starlette.datastructures import UploadFile
from starlette.requests import ClientDisconnect

from .accounting import register_accounting
from .accounts import AccountAccess, Auth, ClaimWorkspace, account
from .assistant import MAX_QUESTIONS, PLANNER, answer, ground_plan, local_plan, question_parts
from .business import register_business
from .config import Settings
from .db import (
    JOB_ATTEMPTS,
    AccountWorkspace,
    Audit,
    Database,
    Document,
    FXAttempt,
    Job,
    PaymentDecision,
    PaymentImport,
    PaymentImportSource,
    Preview,
    Receipt,
    SourceBlob,
    Usage,
    Workspace,
    digest,
    new_token,
)
from .documents import clean_filename, ocr_installed
from .evidence import field_status, source_payment_kind, source_payment_method
from .finance import finance, financial_view, payment_classification, payment_conflicts, units
from .financial_queries import extended_answer
from .fx import RETRY_DELAYS, fx_key
from .group_routes import register_group_routes
from .ledger import duplicate_candidates, make_snapshot, needed_rate, render_csv, rows_for
from .notifications import NotificationDelivery, outcome, receipt_details
from .payments import (
    CSVInput,
    ReconcileInput,
    csv_payment_rows,
    extract_document,
    public_reconciliation,
    reference_identity,
    visible_record,
)
from .providers import ProviderPool
from .reports import render_pdf
from .schema import (
    FIELDS,
    Correction,
    DuplicateDecision,
    ManualExpense,
    QueryPlan,
    Question,
    ReprocessDocument,
    TaxEdit,
    WorkspaceInput,
    WorkspaceUpdate,
    normalize,
    number,
)
from .service import Service, configured_demo_files, legacy_payment_can_reread, make_preview
from .storage import PrivateStorage, StorageUnavailable
from .telegram import TelegramTransport, telegram_ready
from .telegram_routes import register_telegram_routes


def error(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def view_workspace(workspace: Workspace) -> dict:
    return {
        "id": workspace.id,
        "name": workspace.name,
        "reporting_currency": workspace.currency,
        "period_start": workspace.period_start,
        "period_end": workspace.period_end,
        "demo": workspace.demo,
        "revision": workspace.revision,
    }


def owner(session, authorization, workspace_id: str | None = None, *, write=False):
    if isinstance(authorization, AccountAccess):
        requested = authorization.workspace_id or workspace_id
        if not requested or workspace_id and workspace_id != requested:
            error(404, "not_found", "Resource was not found in this workspace")
        workspace = session.scalar(
            select(Workspace)
            .join(AccountWorkspace)
            .where(
                Workspace.id == requested,
                AccountWorkspace.user_id == authorization.user_id,
                ~Workspace.deleting,
            )
            .with_for_update(read=not write, of=Workspace)
        )
        if workspace is None:
            error(404, "not_found", "Resource was not found in this workspace")
        return workspace
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) != 50:
        error(401, "workspace_token_required", "An active workspace token is required")
    hashed = digest(authorization[7:])
    query = select(Workspace).where(Workspace.token_hash == hashed, ~Workspace.deleting)
    workspace = session.scalar(query.with_for_update(read=not write))
    if workspace is None or not secrets.compare_digest(workspace.token_hash, hashed):
        error(401, "invalid_workspace_token", "Workspace access has expired or is invalid")
    if workspace_id is not None and workspace.id != workspace_id:
        error(404, "not_found", "Resource was not found in this workspace")
    return workspace


def scoped(session, model, resource_id, workspace):
    record = session.scalar(select(model).where(model.id == resource_id, model.workspace_id == workspace.id))
    if record is None:
        error(404, "not_found", "Resource was not found in this workspace")
    return record


def checked_edit(session, authorization, receipt_id, revision):
    workspace = owner(session, authorization, write=True)
    receipt = scoped(session, Receipt, receipt_id, workspace)
    job = session.scalar(
        select(Job).where(Job.receipt_id == receipt.id, Job.workspace_id == workspace.id).with_for_update()
    )
    if receipt.revision != revision or job.state in ("queued", "processing"):
        error(409, "revision_conflict", "Receipt changed or is processing. Reload it before editing.")
    return workspace, receipt, job


def create_app(settings: Settings | None = None, *, start_worker=True) -> FastAPI:
    config = settings or Settings()
    db = Database(config)
    service = Service(config, db, ProviderPool(config, db), PrivateStorage(config))

    transport = None
    if telegram_ready(config):
        transport = TelegramTransport(config.telegram_bot_token.get_secret_value())

    @asynccontextmanager
    async def lifespan(_):
        db.migrate()
        api.state.account_client = httpx.Client(timeout=6, follow_redirects=False)
        if telegram_ready(config):
            service.notifications = NotificationDelivery(db, config, api.state.get_telegram_transport())
        worker = threading.Thread(target=service.run, name="receiptor-worker", daemon=True)
        delivery_worker = (
            threading.Thread(
                target=service.notifications.run,
                args=(service.stop,),
                name="receiptor-telegram-outbox",
                daemon=True,
            )
            if start_worker and service.notifications
            else None
        )
        if start_worker:
            worker.start()
        if delivery_worker:
            delivery_worker.start()
        try:
            yield
        finally:
            api.state.account_client.close()
            service.stop.set()
            service.wake.set()
            if start_worker:
                worker.join(timeout=2)
            if delivery_worker:
                delivery_worker.join(timeout=2)
            if transport is not None and (not delivery_worker or not delivery_worker.is_alive()):
                transport.http.close()

    api = FastAPI(
        title="Receiptor AI",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if config.public_mode else "/docs",
        redoc_url=None,
        openapi_url=None if config.public_mode else "/openapi.json",
    )
    api.state.service = service
    api.state.get_telegram_transport = lambda: transport
    api.add_middleware(
        CORSMiddleware,
        allow_origins=[config.frontend_origin],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
        ],
        expose_headers=["X-Receipt-Fingerprint"],
    )

    @api.middleware("http")
    async def request_limits(request: Request, call_next):
        cap = 2 * config.max_workspace_bytes if request.url.path.endswith("/documents") else 65536
        raw_length = request.headers.get("content-length")
        if raw_length is not None and (not raw_length.isdecimal() or int(raw_length) > cap):
            return JSONResponse(
                {"code": "request_too_large", "message": "Request exceeds the size limit"}, 413
            )
        receive = request.receive
        consumed = 0
        exceeded = False

        async def bounded_receive():
            nonlocal consumed, exceeded
            message = await receive()
            consumed += len(message.get("body", b""))
            if consumed > cap:
                exceeded = True
                raise ClientDisconnect()
            return message

        request._receive = bounded_receive
        try:
            response = await call_next(request)
        except ClientDisconnect:
            if not exceeded:
                raise
            response = Response(status_code=413)
        if exceeded:
            response = JSONResponse(
                {"code": "request_too_large", "message": "Request exceeds the size limit"}, 413
            )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @api.exception_handler(HTTPException)
    async def http_error(_, exc):
        details = (
            exc.detail if isinstance(exc.detail, dict) else {"code": "request_error", "message": exc.detail}
        )
        return JSONResponse(details, exc.status_code)

    @api.exception_handler(RequestValidationError)
    async def validation_error(_, exc):
        return JSONResponse(
            {
                "code": "invalid_request",
                "message": "Check the submitted values",
                "details": [
                    {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
                    for item in exc.errors()
                ],
            },
            422,
        )

    @api.get("/health")
    def health():
        return {"status": "ok"}

    @api.get("/ready")
    def ready():
        with db.session() as session:
            session.execute(text("SELECT 1"))
        if service.storage.enabled:
            try:
                service.storage.assert_private()
            except StorageUnavailable:
                error(503, "storage_unavailable", "Private receipt storage is unavailable")
        revision = getenv("RENDER_GIT_COMMIT", "")
        return {
            "status": "ready",
            "revision": revision if re.fullmatch(r"[a-f0-9]{40}", revision) else None,
            "ocr": ocr_installed(config),
            "ai_configured": bool(service.providers.routes()),
            "ai_providers": service.providers.configured_providers(),
            "storage": "private_bucket" if service.storage.enabled else "local_database",
            "mode": "configured_live" if config.public_mode else "local",
            "telegram_notifications": service.notifications is not None,
        }

    def throttle(session, request: Request, key: str, cap: int):
        # Do not accept arbitrary X-Forwarded-For values. Configure the trusted edge in Uvicorn.
        ip = request.client.host if request.client else "unknown"
        hour = int(time.time()) // 3600
        expires = (hour + 2) * 3600
        if not db.reserve(session, f"{key}:{digest(ip)}:{hour}", cap, expires):
            error(429, "rate_limit", "Too many requests. Try again later.")

    @api.post("/api/workspaces", status_code=201)
    def create_workspace(body: WorkspaceInput, request: Request, authorization: Auth = None):
        token, hashed = new_token()
        with db.session(write=True) as session:
            throttle(session, request, "workspaces", 15)
            day = datetime.now(UTC).date().isoformat()
            if not db.reserve(session, f"workspaces:global:{day}", 60, int(time.time()) + 172800):
                error(429, "rate_limit", "New workspace capacity is full. Try another day.")
            workspace = Workspace(
                token_hash=hashed,
                name=body.name,
                currency=body.reporting_currency,
                period_start=body.period_start,
                period_end=body.period_end,
                demo=body.demo,
            )
            session.add(workspace)
            session.flush()
            result = view_workspace(workspace)
            saved_account = isinstance(authorization, AccountAccess) and not body.demo
            if saved_account:
                session.add(AccountWorkspace(workspace_id=workspace.id, user_id=authorization.user_id))
            if body.demo:
                files = configured_demo_files()
                if not files:
                    error(503, "demo_unavailable", "Synthetic samples are unavailable on this server")
                results = service.enqueue(session, workspace, files)
                if any("error" in result for result in results):
                    error(503, "demo_capacity", "The service cannot queue the full synthetic pack right now")
        service.wake.set()
        return result if saved_account else {**result, "token": token}

    @api.get("/api/accounts/workspaces")
    def list_account_workspaces(authorization: Auth = None):
        user_id = account(authorization)
        with db.session() as session:
            return [
                view_workspace(workspace)
                for workspace in session.scalars(
                    select(Workspace)
                    .join(AccountWorkspace)
                    .where(AccountWorkspace.user_id == user_id, ~Workspace.deleting)
                    .order_by(AccountWorkspace.created.desc())
                )
            ]

    @api.post("/api/accounts/workspaces/claim")
    def claim_workspace(body: ClaimWorkspace, authorization: Auth = None):
        user_id = account(authorization)
        with db.session(write=True) as session:
            workspace = session.scalar(
                select(Workspace)
                .where(Workspace.id == body.workspace_id, ~Workspace.deleting, ~Workspace.demo)
                .with_for_update()
            )
            if workspace is None:
                error(404, "not_found", "Guest workspace was not found")
            linked = session.get(AccountWorkspace, workspace.id)
            if linked and linked.user_id == user_id:
                return view_workspace(workspace)
            if linked or not secrets.compare_digest(workspace.token_hash, digest(body.guest_token)):
                error(404, "not_found", "Guest workspace was not found")
            session.add(AccountWorkspace(workspace_id=workspace.id, user_id=user_id))
            _, workspace.token_hash = new_token()
            return view_workspace(workspace)

    @api.get("/api/workspaces/{workspace_id}")
    def get_workspace(workspace_id: str, authorization: Auth = None):
        with db.session() as session:
            return view_workspace(owner(session, authorization, workspace_id))

    @api.patch("/api/workspaces/{workspace_id}")
    def update_workspace(workspace_id: str, body: WorkspaceUpdate, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            if body.revision != workspace.revision:
                error(409, "revision_conflict", "Workspace preferences changed. Reload before saving.")
            workspace.name, workspace.currency = body.name, body.reporting_currency
            workspace.period_start, workspace.period_end = body.period_start, body.period_end
            workspace.revision += 1
            result = view_workspace(workspace)
        service.wake.set()
        return result

    @api.delete("/api/workspaces/{workspace_id}", status_code=202)
    def delete_workspace(workspace_id: str, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            workspace.deleting = True
        service.wake.set()
        return {"state": "deleting"}

    @api.post("/api/workspaces/{workspace_id}/documents", status_code=202)
    async def upload(
        workspace_id: str,
        request: Request,
        authorization: Auth = None,
        idempotency_key: str | None = Header(None, max_length=80),
    ):
        from starlette.concurrency import run_in_threadpool

        def authorize():
            with db.session(write=True) as session:
                workspace = owner(session, authorization, workspace_id, write=True)
                if workspace.demo:
                    error(403, "demo_read_only_uploads", "Start a standard workspace to upload files")
                throttle(session, request, "uploads", 25)

        await run_in_threadpool(authorize)
        if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
            error(415, "multipart_required", "Upload JPG, PNG or PDF files using multipart form data")
        max_bytes = config.max_upload_size_mb * 1_048_576
        files = []
        async with request.form(max_files=config.max_files_per_batch, max_fields=2) as form:
            batch = form.getlist("files")
            if not batch or any(not isinstance(value, UploadFile) for value in batch):
                error(400, "files_required", "Select one or more receipt files")
            loaded = 0
            for file in batch:
                if (file.size or 0) > max_bytes:
                    files.append((file.filename, f"File exceeds {config.max_upload_size_mb} MB"))
                    continue
                data = await file.read(max_bytes + 1)
                loaded += len(data)
                if loaded > config.max_workspace_bytes:
                    files.append((file.filename, "Batch processing size limit reached"))
                else:
                    files.append((file.filename, data if len(data) <= max_bytes else "File too large"))

        def persist():
            with db.session(write=True) as session:
                workspace = owner(session, authorization, workspace_id, write=True)
                return service.enqueue(session, workspace, files, idempotency_key)

        result = await run_in_threadpool(persist)
        service.wake.set()
        return {"files": result}

    @api.get("/api/jobs/{job_id}")
    def get_job(job_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization)
            job = scoped(session, Job, job_id, workspace)
            return {
                "id": job.id,
                "state": job.state,
                "progress": job.progress,
                "attempt": job.attempt,
                "retry_available": job.state == "retryable",
                "error": job.error,
            }

    @api.post("/api/workspaces/{workspace_id}/expenses/manual", status_code=201)
    def manual_expense(workspace_id: str, body: ManualExpense, request: Request, authorization: Auth = None):
        values = {
            key: normalize(key, value) for key, value in body.model_dump(exclude={"request_key"}).items()
        }
        amount, tax, currency = number(values["total"]), number(values["tax"]), values["currency"]
        if (
            not all(values[key] for key in ("merchant", "date", "currency", "total"))
            or not amount
            or amount < 0
        ):
            error(422, "invalid_expense", "Enter the merchant, date, currency and a positive expense amount")
        invalid_tax = body.tax is not None and (
            tax is None or tax < 0 or tax > amount or tax % units(currency)
        )
        if amount % units(currency) or invalid_tax:
            error(422, "invalid_expense", "Check the currency precision and optional tax")
        fields = {
            key: field_status(
                values[key], "high", "confirmed", "Entered by workspace user", source_kind="human", revision=1
            )
            if values.get(key) is not None
            else field_status()
            for key in FIELDS
        }
        metadata = {"document_kind": "receipt", "total_kind": "total", "line_items": []}
        result = {
            **finance(fields, metadata),
            "metadata": metadata,
            "source": "manual",
            "human_reviewed": True,
        }
        record = json.dumps(
            {"type": "user_entered_expense", "entry_id": body.request_key, **values}, ensure_ascii=False
        ).encode()
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            if workspace.demo:
                error(403, "demo_read_only_uploads", "Open a standard workspace to record an expense")
            throttle(session, request, "uploads", 25)
            saved = service.enqueue(
                session,
                workspace,
                [("Manual expense.json", record)],
                body.request_key,
                manual=(fields, result),
            )[0]
            if saved.get("error"):
                error(409, "expense_not_saved", saved["error"])
        service.wake.set()
        return saved

    @api.get("/api/workspaces/{workspace_id}/reconciliation")
    def get_reconciliation(workspace_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            return public_reconciliation(
                make_snapshot(session, workspace, include_reconciliation=True)["reconciliation"]
            )

    @api.post("/api/workspaces/{workspace_id}/payments/import")
    def import_payments(workspace_id: str, body: CSVInput, authorization: Auth = None):
        with db.session(write=not body.preview) as session:
            workspace = owner(session, authorization, workspace_id, write=not body.preview)
            if workspace.demo:
                error(403, "demo_read_only_uploads", "Open a standard workspace to import transactions")
            original = body.content.encode()
            if len(original) > 28_000:
                error(413, "import_too_large", "Choose a UTF-8 CSV under 28 KB")
            fingerprint = digest(body.content.lstrip("\ufeff").replace("\r\n", "\n").rstrip("\n"))
            existing = session.scalar(
                select(PaymentImport).where(
                    PaymentImport.workspace_id == workspace.id, PaymentImport.sha256 == fingerprint
                )
            )
            try:
                headers, mapping, records = csv_payment_rows(body, fingerprint[:24])
            except ValueError as exc:
                error(422, "invalid_csv", str(exc))
            if not body.preview and not existing:
                count = session.scalar(
                    select(func.count())
                    .select_from(PaymentImport)
                    .where(PaymentImport.workspace_id == workspace.id)
                )
                if count >= 30:
                    error(409, "import_limit", "This workspace has reached its transaction import limit")
                filename = clean_filename(body.filename)
                batch = PaymentImport(
                    workspace_id=workspace.id, filename=filename, sha256=fingerprint, rows=[]
                )
                session.add(batch)
                session.flush()
                for record in records:
                    record["filename"] = filename
                    record["import_id"] = batch.id
                batch.rows = [dict(record) for record in records]
                session.add(PaymentImportSource(import_id=batch.id, data=original))
            return {
                "columns": headers,
                "mapping": mapping,
                "rows": [
                    visible_record(record)
                    for record in (existing.rows if not body.preview and existing else records)
                ],
                "duplicate": existing is not None,
                "committed": not body.preview,
            }

    @api.get("/api/workspaces/{workspace_id}/payments/import/{import_id}/source")
    def payment_import_source(workspace_id: str, import_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            batch = scoped(session, PaymentImport, import_id, workspace)
            source = session.get(PaymentImportSource, batch.id)
            if source is None:
                error(404, "not_found", "Original CSV content is unavailable")
            return Response(
                source.data,
                media_type="text/plain",
                headers={
                    "Content-Disposition": f"attachment; filename*=UTF-8''{quote(batch.filename + '.txt', safe='')}"
                },
            )

    @api.post("/api/workspaces/{workspace_id}/reconciliation")
    def decide_payment(workspace_id: str, body: ReconcileInput, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            view = make_snapshot(session, workspace, include_reconciliation=True)["reconciliation"]
            if body.revision != view["revision"]:
                error(409, "revision_conflict", "Reconciliation changed. Refresh before saving.")
            payment = next((item for item in view["payments"] if item["id"] == body.payment_id), None)
            expense = next((item for item in view["expenses"] if item["id"] == body.receipt_id), None)
            if not payment:
                error(404, "not_found", "Payment source was not found in this workspace")
            if body.action == "unlink":
                if payment["linked_receipt_id"] != body.receipt_id:
                    error(404, "not_found", "This payment is not linked to that receipt")
            elif not expense:
                error(404, "not_found", "Verified expense was not found in this workspace")
            elif body.action == "link":
                if (
                    payment["state"] != "unmatched"
                    or payment["currency"] != expense["currency"]
                    or payment["direction"] != expense["expected_direction"]
                    or number(payment["amount"]) > number(expense["due"])
                ):
                    error(
                        409,
                        "payment_conflict",
                        "Select an unlinked payment or refund in the same currency and within the open balance",
                    )
            elif not any(
                item["receipt_id"] == expense["id"] and item["rejected"] == (body.action == "restore")
                for item in payment["suggestions"]
            ):
                error(409, "suggestion_conflict", "This suggestion changed. Refresh before saving.")
            event = PaymentDecision(
                workspace_id=workspace.id,
                revision=body.revision + 1,
                payment_key=payment["key"],
                action=body.action,
                data={"receipt_id": body.receipt_id, "signature": expense["signature"] if expense else None},
            )
            session.add(event)
            if body.action == "link":
                merchant = (expense or {}).get("merchant") or payment.get("merchant") or "Receipt"
                service.notify(
                    session,
                    workspace.id,
                    f"payment:{event.revision}",
                    "reconciliation",
                    outcome("PAYMENT RECONCILED", f"{merchant} · {payment['currency']} {payment['amount']}"),
                    receipt_id=body.receipt_id,
                )
            return {"revision": event.revision}

    @api.get("/api/workspaces/{workspace_id}/receipts")
    @api.get("/api/workspaces/{workspace_id}/analytics")
    def analytics(workspace_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            snapshot = make_snapshot(session, workspace)
            usages = [
                {
                    "provider": row.provider,
                    "receipt_id": row.receipt_id,
                    "model": row.model,
                    "status": row.status,
                    "purpose": row.purpose,
                    **row.data,
                }
                for row in session.scalars(
                    select(Usage).where(Usage.workspace_id == workspace.id).order_by(Usage.created)
                )
            ]
            snapshot["usage"] = usages
            snapshot["call_budget"] = service.providers.budget_status(session, workspace, datetime.now(UTC))
            snapshot["ai_providers"] = [] if workspace.demo else service.providers.configured_providers()
            return snapshot

    @api.get("/api/receipts/{receipt_id}")
    def detail(receipt_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization)
            receipt = scoped(session, Receipt, receipt_id, workspace)
            job = session.scalar(
                select(Job).where(Job.receipt_id == receipt.id, Job.workspace_id == workspace.id)
            )
            snapshot = make_snapshot(session, workspace)
            row = next(row for row in snapshot["rows"] if row["id"] == receipt.id)
            fields, financial = financial_view(receipt.fields, receipt.result, receipt.evidence)
            audit = [
                {
                    "kind": event.kind,
                    "revision": event.revision,
                    "created": event.created,
                    "data": {key: value for key, value in event.data.items() if key != "prior"},
                }
                for event in session.scalars(
                    select(Audit)
                    .where(Audit.receipt_id == receipt.id, Audit.workspace_id == workspace.id)
                    .order_by(Audit.created)
                )
            ]
            document = scoped(session, Document, receipt.document_id, workspace)
            records = (
                extract_document(receipt, document, row["document_kind"])
                if row["document_kind"] == "payment"
                else []
            )
            payment = records[0] if records else {}
            metadata = financial.get("metadata", {})
            return {
                **row,
                "classification": {
                    "document_kind": row["document_kind"] or "unknown",
                    "locked_kind": source_payment_kind(receipt.evidence)
                    in ("payment", "history", "order_confirmation")
                    or row["document_kind"] == "multiple",
                    "total_kind": financial.get("metadata", {}).get("total_kind", "unknown"),
                    "direction": payment.get("direction", "unknown"),
                    "status": payment.get("status", "unknown"),
                    "purpose": payment.get("purpose") or "unknown",
                    "method": financial.get("metadata", {}).get("payment_review", {}).get("method")
                    or source_payment_method(receipt.evidence)
                    or "",
                    "masked_reference": payment.get("reference"),
                    "source_payment": metadata.get("source_payment", {}),
                },
                "fields": fields,
                "evidence": [*receipt.evidence, *financial.get("review_evidence", [])],
                "result": {key: value for key, value in financial.items() if key != "review_evidence"},
                "fingerprint": snapshot["fingerprint"],
                "audit": audit,
                "payment_reread_available": legacy_payment_can_reread(receipt, job),
            }

    @api.get("/api/receipts/{receipt_id}/preview/{page}")
    def preview_page(receipt_id: str, page: int, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization)
            receipt = scoped(session, Receipt, receipt_id, workspace)
            document = scoped(session, Document, receipt.document_id, workspace)
            stored = session.get(Preview, (document.id, page))
            if not stored:
                source = session.get(SourceBlob, document.id)
                if source and 1 <= page <= document.pages:
                    stored = make_preview(source, document, page)
            if not stored:
                error(404, "preview_pending", "This preview is not available yet")
            return Response(
                stored.image if hasattr(stored, "image") else stored.data, media_type="image/jpeg"
            )

    @api.get("/api/receipts/{receipt_id}/original")
    def original(receipt_id: str, request: Request, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization)
            receipt = scoped(session, Receipt, receipt_id, workspace)
            document = scoped(session, Document, receipt.document_id, workspace)
            throttle(session, request, "original-download", 60)
            source = session.get(SourceBlob, document.id)
        if source is not None:
            content = source.data
        elif document.remote:
            try:
                content = service.storage.get(f"{document.workspace_id}/{document.id}")
            except httpx.HTTPError:
                error(503, "storage_unavailable", "The original document is temporarily unavailable")
        else:
            error(404, "original_unavailable", "The original document is unavailable")
        return Response(
            content,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.name, safe='')}"},
        )

    @api.patch("/api/receipts/{receipt_id}")
    def edit(receipt_id: str, body: Correction, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace, receipt, _ = checked_edit(session, authorization, receipt_id, body.revision)
            saved_fields, saved_result = financial_view(receipt.fields, receipt.result, receipt.evidence)
            previous = next(
                row for row in make_snapshot(session, workspace)["rows"] if row["id"] == receipt.id
            )
            fields = dict(saved_fields)
            changes = {}
            for name in set(body.changes) | set(body.confirmations):
                prior = fields.get(name, field_status())
                if name in body.changes:
                    value = normalize(name, body.changes[name])
                else:
                    value = prior["value"]
                    if value is None:
                        error(422, "empty_confirmation", "Enter a value before confirming a missing field")
                same_value = value == prior["value"]
                if same_value and prior.get("source_kind") == "human":
                    continue
                fields[name] = {
                    **prior,
                    "value": value,
                    "status": "confirmed" if value is not None else "missing",
                    "confidence": "high" if value is not None else "unknown",
                    "reasons": ["Confirmed by workspace user"]
                    if value is not None
                    else ["Cleared by workspace user"],
                    "revision": receipt.revision + 1,
                    "evidence_ref": prior["evidence_ref"] if same_value else None,
                    "source_kind": "human",
                }
                if not same_value and prior["value"] is not None:
                    fields[name]["alternatives"] = list(
                        dict.fromkeys([prior["value"], *prior["alternatives"]])
                    )[:8]
                changes[name] = {"before": prior["value"], "after": value}
            metadata = dict(
                saved_result.get("metadata")
                or {"document_kind": "unknown", "total_kind": "unknown", "line_items": []}
            )
            if (
                fields.get("total", {}).get("status") == "confirmed"
                and metadata.get("document_kind") != "payment"
                and saved_result.get("metadata", {}).get("total_kind") in (None, "unknown", "total")
            ):
                metadata["total_kind"] = "total"
                metadata["reviewed_total_kind"] = "total"
            if body.classification:
                classification = body.classification.model_dump(exclude_none=True)
                current_kind = previous["document_kind"]
                new_kind = classification.pop("document_kind", current_kind)
                source_kind = source_payment_kind(receipt.evidence)
                if (
                    source_kind in ("payment", "history", "order_confirmation") or current_kind == "multiple"
                ) and new_kind != current_kind:
                    error(
                        422,
                        "source_kind_conflict",
                        "A payment or multi-transaction source must keep its document type.",
                    )
                if (
                    new_kind
                    and classification
                    and new_kind != "payment"
                    and set(classification) - {"total_kind"}
                ):
                    error(422, "payment_classification", "Payment details require a single payment document.")
                if new_kind and new_kind != current_kind:
                    changes["document_kind"] = {"before": current_kind, "after": new_kind}
                    metadata.update(document_kind=new_kind, reviewed_document_kind=new_kind)
                total_kind = classification.pop("total_kind", None)
                if total_kind is not None and total_kind != saved_result.get("metadata", {}).get(
                    "total_kind"
                ):
                    changes["total_kind"] = {
                        "before": saved_result.get("metadata", {}).get("total_kind"),
                        "after": total_kind,
                    }
                    metadata["total_kind"] = total_kind
                    metadata["reviewed_total_kind"] = total_kind
                review = dict(metadata.get("payment_review", {}))
                for key, updated in classification.items():
                    before = review.get(key, metadata.get("source_payment", {}).get(key))
                    if updated != before:
                        changes[f"payment_{key}"] = {
                            "before": reference_identity(before)[0] if key == "reference" else before,
                            "after": reference_identity(updated)[0] if key == "reference" else updated,
                        }
                        review[key] = updated
                if review:
                    metadata["payment_review"] = review
                if conflict := payment_conflicts(metadata):
                    error(
                        422,
                        "payment_source_conflict",
                        f"Payment {conflict[0]} contradicts the readable original. Match the source before saving.",
                    )
                payment = payment_classification(metadata)
                if payment.get("direction") == "incoming" and payment.get("purpose") == "merchant_expense":
                    error(
                        422, "payment_purpose_conflict", "An incoming payment cannot be a merchant expense."
                    )
            tax_edits = dict(body.tax_components)
            if "tax" in changes:
                original_ref = saved_fields.get("tax", {}).get("evidence_ref")
                for part in metadata.get("tax_components", []):
                    if (
                        original_ref
                        and part.get("also_component")
                        and part.get("evidence_ref") == original_ref
                    ):
                        tax_edits.setdefault(
                            part["id"], TaxEdit(amount=fields["tax"]["value"], rate=part["rate"])
                        )
            if tax_edits:
                parts = {part["id"]: dict(part) for part in metadata.get("tax_components", [])}
                if not tax_edits.keys() <= parts.keys():
                    error(422, "unknown_tax_component", "Select a tax component from this receipt")
                for key, edit in tax_edits.items():
                    part = parts[key]
                    updated = edit.model_dump()
                    before = {name: part[name] for name in updated}
                    if before == updated and part["status"] in ("confirmed", "missing"):
                        continue
                    changes[f"tax_component:{key}"] = {
                        "label": part["label"],
                        "before": before,
                        "after": updated,
                    }
                    if before != updated:
                        part["original_evidence_ref"] = part.get(
                            "original_evidence_ref", part["evidence_ref"]
                        )
                        part["evidence_ref"] = None
                    part.update(
                        updated,
                        reviewed=True,
                        status="confirmed" if edit.amount is not None else "missing",
                        confidence="high" if edit.amount is not None else "unknown",
                    )
                metadata["tax_components"] = list(parts.values())
            math = finance(fields, metadata)
            completed = (
                body.complete
                and not math["flags"]
                and not receipt.result.get("human_reviewed")
                and not previous["financial_ready"]
            )
            if not changes and not completed:
                return {"id": receipt.id, "revision": receipt.revision}
            receipt.fields = fields
            receipt.result = {
                **saved_result,
                **math,
                "metadata": metadata,
                "review": bool(math["flags"]),
                "human_reviewed": not math["flags"],
                "awaiting_automatic_fx": False,
            }
            receipt.revision += 1
            session.add(
                Audit(
                    workspace_id=workspace.id,
                    receipt_id=receipt.id,
                    revision=receipt.revision,
                    kind="human_edit" if changes else "verification_completed",
                    data=changes,
                )
            )
            service.notify_review_transition(session, workspace, receipt, previous)
            result = {"id": receipt.id, "revision": receipt.revision}
        service.wake.set()
        return result

    @api.post("/api/receipts/{receipt_id}/reprocess", status_code=202)
    def reprocess(receipt_id: str, body: ReprocessDocument, request: Request, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace, receipt, job = checked_edit(session, authorization, receipt_id, body.revision)
            if receipt.result.get("source") == "manual":
                error(422, "no_document", "This manual entry has no original document to reprocess.")
            throttle(session, request, "reprocess", 12)
            day = datetime.now(UTC).date().isoformat()
            if not db.reserve(session, f"reprocess:{workspace.id}:{day}", 30, int(time.time()) + 172800):
                error(429, "reprocess_limit", "This workspace reached its daily document reprocessing limit.")
            receipt.result = {**receipt.result, "reprocess_previous_job": job.state}
            job.state, job.progress, job.error, job.attempt = "queued", "queued", None, 0
            result = {"id": job.id, "state": job.state}
        service.wake.set()
        return result

    @api.post("/api/receipts/{receipt_id}/retry", status_code=202)
    def retry(receipt_id: str, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, write=True)
            receipt = scoped(session, Receipt, receipt_id, workspace)
            job = session.scalar(
                select(Job)
                .where(Job.receipt_id == receipt.id, Job.workspace_id == workspace.id)
                .with_for_update()
            )
            legacy_payment = legacy_payment_can_reread(receipt, job)
            if legacy_payment or job.state == "retryable" and job.attempt < JOB_ATTEMPTS:
                if any(field.get("source_kind") == "human" for field in receipt.fields.values()) or any(
                    part.get("status") == "confirmed" or "original_evidence_ref" in part
                    for part in receipt.result.get("metadata", {}).get("tax_components", [])
                ):
                    error(
                        409,
                        "human_revision",
                        "This receipt has human corrections. Continue review in Studio.",
                    )
                if legacy_payment:
                    receipt.result = {**receipt.result, "reread_saved_payment": True}
                job.state, job.progress, job.error = "queued", "queued", None
            elif job.state not in ("queued", "processing"):
                error(409, "retry_unavailable", "No retry is available for this receipt")
            result = {"id": job.id, "state": job.state}
        service.wake.set()
        return result

    @api.post("/api/receipts/{receipt_id}/retry-fx", status_code=202)
    def retry_fx(receipt_id: str, request: Request, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, write=True)
            receipt = scoped(session, Receipt, receipt_id, workspace)
            throttle(session, request, "fx", 12)
            pair = needed_rate(receipt, workspace)
            if not pair or pair[0] == pair[1] or pair[2] > datetime.now(UTC).date().isoformat():
                error(422, "fx_not_ready", "Check the receipt amount, original currency and date")
            attempt = session.scalar(
                select(FXAttempt).where(FXAttempt.cache_key == fx_key(*pair)).with_for_update()
            )
            if attempt and attempt.attempts >= len(RETRY_DELAYS):
                attempt.attempts = 0
                attempt.next_at = max(attempt.next_at, int(time.time()))
        service.wake.set()
        return {"state": "scheduled"}

    @api.post("/api/receipts/{receipt_id}/duplicate-decision")
    def decide_duplicate(receipt_id: str, body: DuplicateDecision, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace, receipt, _ = checked_edit(session, authorization, receipt_id, body.revision)
            duplicates = duplicate_candidates(rows_for(session, workspace.id))
            candidate = next(
                (row for row in duplicates[receipt.id] if row["receipt_id"] == body.candidate_id), None
            )
            if candidate is None:
                error(404, "candidate_not_found", "Duplicate candidate is no longer available")
            if candidate["reason"] in ("exact", "payment_reference") and body.action == "keep_both":
                error(422, "exact_duplicate", "Identical files or payment references are counted once")
            previous = next(
                row for row in make_snapshot(session, workspace)["rows"] if row["id"] == receipt.id
            )
            decisions = dict(receipt.decisions)
            if body.action == "restore":
                decisions.pop(body.candidate_id, None)
            else:
                decisions[body.candidate_id] = {"action": body.action, "signature": candidate["signature"]}
            if decisions == receipt.decisions:
                return {"revision": receipt.revision}
            receipt.decisions = decisions
            receipt.revision += 1
            session.add(
                Audit(
                    workspace_id=workspace.id,
                    receipt_id=receipt.id,
                    revision=receipt.revision,
                    kind="duplicate_decision",
                    data=body.model_dump(),
                )
            )
            service.notify_review_transition(session, workspace, receipt, previous)
            if body.action == "confirm" and candidate["reason"] != "exact":
                summary = {
                    field: receipt.fields.get(field, {}).get("value")
                    for field in ("merchant", "total", "currency")
                }
                service.notify(
                    session,
                    workspace.id,
                    f"duplicate:{receipt.id}:{receipt.revision}",
                    "financial",
                    outcome(
                        "DUPLICATE RECEIPT EXCLUDED",
                        receipt_details(summary) + "\n\nThis copy was excluded from verified spending.",
                    ),
                    receipt_id=receipt.id,
                )
            return {"id": receipt.id, "revision": receipt.revision}

    @api.get("/api/proofs/{proof_id}")
    def proof(
        proof_id: str,
        fingerprint: Annotated[str | None, Query(max_length=64)] = None,
        authorization: Auth = None,
    ):
        with db.session() as session:
            workspace = owner(session, authorization)
            snapshot = make_snapshot(session, workspace)
            if proof_id not in (
                "verified",
                "provisional",
                "unknown",
                "fx_pending",
                "excluded",
                "possible_duplicate",
                "payment_held",
                "processing",
            ):
                error(404, "proof_not_found", "This proof is unavailable")
            rows = snapshot["rows"]
            snapshot["usage"] = []
            return {
                **snapshot,
                "rows": [],
                "kind": proof_id,
                "stale": bool(fingerprint and fingerprint != snapshot["fingerprint"]),
                "included": [row for row in rows if row["inclusion"] == proof_id],
                "other": [row for row in rows if row["inclusion"] != proof_id],
                "method": "Original total × historical FX, rounded per receipt (half up), then summed",
            }

    @api.post("/api/workspaces/{workspace_id}/assistant/query")
    def query(workspace_id: str, body: Question, authorization: Auth = None):
        parts = question_parts(body.question)
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            if len(parts) > 1:
                snapshot = make_snapshot(session, workspace, include_reconciliation=True)
                results = [
                    extended_answer(
                        session, workspace, part, snapshot, user_id=getattr(authorization, "user_id", None)
                    )
                    or answer(local_plan(part), snapshot, "local")
                    for part in parts[:MAX_QUESTIONS]
                ]
                notes = [
                    result["answer"] if result["action"] != "unsupported" else f"Could not answer: {part}."
                    for part, result in zip(parts, results, strict=False)
                ]
                if len(parts) > MAX_QUESTIONS:
                    notes.append(
                        f"Ask the remaining questions separately. Each request can include up to {MAX_QUESTIONS}."
                    )
                return {
                    "answer": "\n".join(notes),
                    "action": "compound",
                    "interpretation": "local",
                    "fingerprint": snapshot["fingerprint"],
                    "facts": [result["facts"] for result in results],
                    "citations": list(
                        {cite["id"]: cite for result in results for cite in result["citations"]}.values()
                    )[:100],
                }
            extension = extended_answer(
                session, workspace, body.question, user_id=getattr(authorization, "user_id", None)
            )
            if extension is not None:
                return extension
            local = local_plan(body.question)
            if local.action != "unsupported":
                return answer(local, make_snapshot(session, workspace), "local")
            if body.refresh_plan is not None:
                result = answer(
                    ground_plan(body.question, body.refresh_plan),
                    make_snapshot(session, workspace),
                    "provider",
                )
                return {**result, "query_plan": body.refresh_plan}
        plan = None
        if not workspace.demo and not body.local_only:
            plan, _ = service.providers.generate(
                workspace_id,
                None,
                QueryPlan,
                f"{PLANNER}\nUser question: {body.question}",
                [],
                [],
                "assistant",
            )
        interpretation = "provider" if plan is not None else "local"
        plan = ground_plan(body.question, plan) if plan is not None else local_plan(body.question)
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            result = answer(plan, make_snapshot(session, workspace), interpretation)
            return {**result, "query_plan": plan} if interpretation == "provider" else result

    @api.get("/api/workspaces/{workspace_id}/export")
    def export(
        workspace_id: str,
        format: Annotated[str, Query(pattern="^(csv|pdf)$")] = "csv",
        authorization: Auth = None,
    ):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            snapshot = make_snapshot(session, workspace)
        return Response(
            render_pdf(snapshot) if format == "pdf" else render_csv(snapshot),
            media_type="application/pdf" if format == "pdf" else "text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="receiptor-ledger.{format}"',
                "X-Receipt-Fingerprint": snapshot["fingerprint"],
            },
        )

    register_accounting(api, db, owner, error)
    register_business(api, service, owner, scoped, error)
    register_group_routes(api, service, owner, scoped, error)
    register_telegram_routes(api, service, owner, error)
    return api


app = create_app()
