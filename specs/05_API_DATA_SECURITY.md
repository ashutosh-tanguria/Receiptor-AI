# 05 — API, persistence and security

## Data model (implement migrations, not just a diagram)
- workspaces: uuid, token_hash, reporting_currency, optional period start/end, policy/version, created_at, usage limits and deletion state.
- documents: uuid, workspace FK, private storage key, original filename, validated MIME, bytes/page count, SHA-256, type, upload state. Duplicate SHA allowed; client idempotency key unique per workspace/request, distinct intentional uploads still allowed.
- receipts: uuid, workspace/document FK, status, validated JSONB fields and line items, flags, provenance/evidence refs, category, revision, duplicate decision, FX snapshot ID, signed Decimal amount/converted minor units, timestamps.
- processing_jobs: id, workspace/document/receipt refs, queued/processing/retryable/failed/done, attempt, lease_until, claim_token, next_run, sanitized error, progress, timestamps. Atomic claim and result writes. Index pending jobs and workspace/status. Separate job status from review status.
- fx_observations: immutable ID, base/quote, requested date, observed date, numeric rate, provider metadata, fetched_at. cache key points to observation; old references remain stable.
- audit_events: id, workspace/receipt ref, kind, revision, old/new fields or diff, source, timestamp. Avoid leaking secrets. User corrections and decisions are tracked.
- usage_events/counters: scoped request ID, provider, attempt, status, calls/tokens when actually returned, atomic budget counter. Track reserved/used separately; timeout outcome unknown still counts conservatively.
- Optional extension: payment_rows and canonical_expenses + source_links with unique active source association; preserve immutable extraction provenance. Implement migration and single canonical ledger only if P0 green. See 04.

Use foreign keys and composite workspace constraints or explicit transactional checks so cross-workspace joins cannot leak or attach records. Use NUMERIC or decimal strings, never float. Stable revisions, optimistic concurrency on edits, indexes on workspace/document/status. No unnecessary separate normalized tables if validated JSONB simpler. Storage objects must be private; random keys scoped by workspace. Persist before enqueue; on failure clean up orphan objects using safe owner-scoped retries.

## HTTP contracts
JSON error `{code,message,details?}` sanitized; 400 malformed, 401 invalid token, 404 inaccessible object, 409 revision conflict, 413 too large, 415 invalid type, 422 validation, 429 budget, 503 retryable provider. Auth `Authorization: Bearer <opaque workspace token>` or consistent X-Workspace-Token; generate 32 random bytes, hash server-side, constant-time compare, never in URLs/logs. Workspace creation response returns token once; client persists securely enough for guest refresh (prefer HttpOnly same-origin cookie through proxy if feasible; otherwise sessionStorage token and strict XSS controls, explain tab lifetime). Never derive workspace from caller-supplied ID alone. Do not put service key in browser. All resource routes check token owner and workspace.

| Endpoint | Contract |
|---|---|
| POST /api/workspaces | `{name, reporting_currency, period?}` → `{id,token}`; cap/rate-limit |
| GET/PATCH /api/workspaces/{id} | preferences, revision; currency/period changes trigger affected recompute |
| POST /api/workspaces/{id}/documents | multipart files, optional request idempotency; per-file result, document/receipt/job IDs or error; async 202 |
| GET /api/jobs/{id} | status, progress, retry availability, safe error |
| GET /api/workspaces/{id}/receipts | authorized filtered/paginated rows |
| GET /api/receipts/{id} | fields, evidence, flags, snapshot, revision, signed preview link or proxied image |
| PATCH /api/receipts/{id} | `{revision, changes, confirmations?}`; rerun deterministic steps; revision conflict 409 |
| POST /api/receipts/{id}/retry | bounded retry, idempotent while active; never rerun completed blindly |
| POST /api/receipts/{id}/duplicate-decision | `{revision, candidate_id, action:confirm/keep_both/restore}` |
| GET /api/workspaces/{id}/analytics | canonical totals/counts, grouped data, proof refs, snapshot fingerprint |
| GET /api/proofs/{id} | scoped derivation, included/excluded sources, rates, snapshot |
| POST /api/workspaces/{id}/assistant/query | `{question}` → structured facts, rendered answer, receipt citations, snapshot |
| GET /api/workspaces/{id}/export?format=csv | same canonical scope, visible unresolved rows, fingerprint; CSV streamed |
| DELETE /api/workspaces/{id} | explicit UI confirmation, invalidate token, remove files/rows with resumable cleanup; no anonymous access |
| GET /health | cheap liveness, readiness separately if needed; no secret/config details |

Optional payments: POST /workspaces/{id}/transactions/import (CSV with mapping preview), POST /expenses/{id}/source-decision with revision and candidate IDs; GET payment matching queue. Use same auth/scoping and canonical totals. Avoid claiming endpoint exists if not implemented. Document OpenAPI and actual routes.

## Public demo threat model
Restrict CORS to explicit frontend origin; no wildcard credentials. Avoid XSS (React escapes, no unsafe HTML), CSRF if cookie auth, malicious file names/path traversal, content-type spoofing, oversized/compressed images, encrypted/bad PDFs, resource exhaustion. Limit bytes before reading entire body, dimensions/pages/rows, worker concurrency; subprocess OCR timeout, safe temp paths, close file handles and delete temporary copies. No arbitrary URLs or SSRF. Never execute text from receipt; fixed schema and allowlisted read-only tools. Prompt injection heuristics only warnings, not guarantee; no sensitive tool or secret available to model. Use sample/public synthetic data notice before upload. Do not log full text, keys, full transaction IDs or signed URLs. Do not send PII to optional trace systems. Store minimal data, workspace expiry/cleanup strategy and manual deletion. Service role bypasses RLS: verify backend authorization for every ID route and private file request. If deletion partially fails, mark deleting, revoke access immediately and retry cleanup; no claim of physical erasure until success. Use TLS in public deploy. CSV formula injection: escape dangerous leading chars incl whitespace/tab/CR for untrusted text fields; serialize trusted validated numeric fields normally, including negatives. Quote CSV using library. Budget/rate-limit workspace creation and AI globally as well as per workspace/IP. No paid API or billing bypass.
