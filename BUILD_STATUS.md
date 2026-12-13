# Receiptor AI build status

## Payment screenshot corrective release

December 13, 2026, 11:56 IST. Baseline `a173d7b`. The release updates OCR, payment evidence and financial eligibility, the saved-original reread, Verification Studio and the Telegram outcome path. It uses the existing database schema.

| Private sample | Baseline result | Corrected local result |
| --- | --- | --- |
| Dark PhonePe, 360 × 800 | Payee supported. OCR read the currency glyph as a percent mark and missed the header date. Correct proposed amount, currency and date remained unsupported. | Payee, amount, currency and date supported. Both printed amounts corroborated one successful outgoing payment. |
| Light PhonePe, 720 × 1600 | Block OCR combined the icon, payee and corrupted amount into one region. Correct proposed payee, amount and currency remained unsupported. The local-only path also raised an exception on an empty merchant candidate list. The date was supported. | Sparse OCR separated the payee. Bounded crops recovered both printed amounts and their rupee glyphs. All four core fields are supported. |

- Baseline checks used actual private images, Tesseract output and simulated schema-valid AI candidates. The corrected upload and reread used isolated local storage and zero external AI calls. Both screenshots retained unknown tax and subtotal. Merchant purpose was their only remaining review. A saved original was reprocessed without uploading it again. After purpose confirmation, both contributed once to the same ledger, assistant, CSV, PDF and accounting export. The images and raw OCR are excluded from Git.
- Payment captions, not invoice arithmetic, establish amount semantics. The crop coordinates are projected back to the source preview. Matching amounts corroborate each other and conflicting amounts stay in review. Promotions, identifiers and unlabeled numbers remain outside the transaction amount search. Recognizable payments use local OCR when sufficient. Any model fallback for those documents receives filtered claims without the screenshot or raw OCR.
- The consolidated backend run exited 0 with 78 tests using `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q --tb=short`. Ruff, Next.js lint and type checking, and the production build passed. Ten Chromium journeys passed against an isolated local database with simulated Telegram settings, including payment purpose, candidate selection, duplicate reconciliation, accounting and notification preference layout at 390 px and 1280 px. The payment candidate response was simulated. Payment screenshot extraction used real Tesseract against generated light, dark and compressed samples.
- Telegram notifications use the existing transactional outbox and private binding. Outgoing payments with unresolved purpose now produce an actionable review outcome. The held-to-verified transition emits one verified outcome after a successful financial save. Read-only hosted checks before release found prior Bot API acknowledgements and three Telegram capture jobs. The first check found one guest binding. The follow-up found zero active bindings. Two extracts and two targeted rereads on the inspected payment/capture records completed successfully with Gemini. Render’s webhook rejected a request without its secret with HTTP 401. [Telegram setup and wake-up behavior](docs/DEPLOYMENT.md#optional-capture-release-checks)

**Production verification, December 13, 2026, 12:05 IST.** Render readiness returned the exact engineering revision [`32e506c`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/32e506c), which includes payment OCR commit [`8ca05fa`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/8ca05fa). The linked Vercel deployment succeeded and the production app opened in a fresh Chromium session at mobile and desktop widths. A synthetic payment supplied both amount regions, entered INR 240.00 of verified spending only after purpose confirmation, and contributed once after an exact repeat. Repeated saves, source authorization, original bytes, preference persistence and CSV, PDF and accounting checks passed. The hosted payment run used zero model calls. Production had no active Telegram pairing at the time of the check. A fresh private-chat delivery requires the intended workspace to be paired. [Vercel deployment](https://vercel.com/ashutosh-tangurias-projects/receiptor-ai/9WDnWo23FHQTqhJcDqJosMahKWjX) · [Redacted smoke evidence](docs/evidence/release/payment-corrective-smoke.json)

## Accounts, collaboration, claims and accounting release

December 13, 2026, 01:58 IST. Engineering started from deployed source checkpoint `33e11a3`. The first local release commit was `96653cc`.

- Account-owned workspaces use server-verified Supabase identities. Explicit guest claims preserve stored records and pairing, revoke the guest token and outlive guest expiry. Group invitations bind named participants to verified accounts. Policy checks, independent manager/finance decisions and reimbursements record their own history. Accounting exports use the canonical verified ledger.
- Backend regression exited 0 with **67 tests** including actual Tesseract on synthetic receipts, simulated Supabase identity and simulated Telegram delivery. PostgreSQL 18 upgraded the synthetic legacy schema 8 to 11, reapplied migrations, preserved its workspace and enforced RLS and revoked Data API grants for seven added tables. Frontend lint, type checking and production build passed. Nine Chromium regression journeys passed with local OCR and simulated Telegram configuration. A separate Chromium journey with simulated identity passed account sign-in, guest claim, session restoration, invitation, role assignment, business access and sign-out at 390, 768 and 1280 px.
- Local OCR recovered the payee and reference on the supplied private PhonePe screenshot. It read outgoing direction and left amount, currency, date and status unresolved. The independent synthetic case verifies the complete workflow including explicit INR 50 inclusion and Telegram outcome deduplication. The real screenshot stayed local.
- Hosted accounts require publishable-key settings for the existing Supabase project and configured email delivery. Google OAuth, actual Telegram delivery, and imports into the named accounting applications require separate verification. [Deployment and account setup](docs/DEPLOYMENT.md) · [Financial workflows](docs/FINANCIAL_WORKFLOWS.md)

**Hosted acceptance, December 13, 2026, 02:04 IST.** Production Vercel served the revised Verification Studio and accounting bundles. Render served the new routes with private Storage and configured live AI. The hosted six-file smoke passed all seven checks with six successful Gemini Flash Lite extractions, historical USD and EUR conversion, source privacy, corrections, citations, CSV and PDF. An independent hosted synthetic payment entered verified spending once and matched its accounting export. Telegram and account tests used simulated services. [Smoke evidence](docs/evidence/release/hosted-final-smoke.json) · [Vercel deploy](https://vercel.com/ashutosh-tangurias-projects/receiptor-ai/8XsrftxTMmeoSKV6LFxKryDVZJH7)

## Final mission phase status

| Phase | Result |
| --- | --- |
| P0 Payment review and Telegram | Manual correction and merchant classification passed. Local OCR could read only part of the private PhonePe image. The outcome outbox and secure links passed simulated delivery. |
| P1 Accounts | Code and claim migration verified with simulated identity. Hosted Auth requires the owner’s project settings. |
| P2 Groups | Invitation expiry and revocation, access checks, allocations and transfer permissions passed locally. |
| P3 Business | Policy, manager and finance decisions, rejection, resubmission and recorded reimbursement passed locally. |
| P4 Accounting | Verified rows, refunds, currency, unknown tax and file generation passed. Imports into accounting products remain open. |
| P5 UI | Nine browser regressions and a separate account/group browser journey passed. Physical-device QA remains open. |
| P6 Assistant | Canonical ledger and source citations passed. Group and business answers use scoped records. |
| P7 Integrity and security | Authorization isolation and the PostgreSQL 8–11 migration rehearsal passed. |
| P8 Regression | 67 Python tests and nine Chromium regression journeys passed. |
| P9 Handoff | Release and deployment documentation updated. |
| P10 Deployment | Vercel and Render are serving the new release. Hosted workflow outcomes appear below. |
| P11 Submission | Demo recording and submission remain owner actions. |

## Payment review checkpoint

December 13, 2026, 01:36 IST. Started from `33e11a3`. No staged work was present. The local PhonePe image is ignored by Git.

- Verification Studio records document type, amount semantics, payment direction, status, purpose, method and UTR. An explicitly confirmed outgoing merchant payment can enter verified spending when the essential fields and FX pass. Incoming transfers, failed and pending payments, and personal transfers stay held. A matching reference excludes repeated payment evidence. A matching later invoice is held for duplicate review.
- Manual verification and later FX resolution publish a durable, scoped outcome after the financial commit. Unchanged saves produce no new revision or notification. The existing Telegram pairing and quiet hours remain in use.
- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q --tb=short` passed 64 tests with a compressed dark-mode receipt, ignored cashback, exact INR 50 inclusion, a later matching invoice, and a simulated Telegram transition with secure links. Next.js lint, typecheck and production build passed. Full private-image extraction and real paired-chat delivery remain unverified.

## Final receipt outcomes and financial assistant

December 12, 2026, 22:06 IST. Started from `1cbe91d` on the deployed `main` branch.

- Web, mobile and Telegram intake now publish one receipt outcome per processing attempt in the committed PostgreSQL outbox. The Telegram sender runs independently of extraction, keeps receipt links on individual messages, honors the existing private binding and preferences, and retries explicit transient errors. Render Free can defer delivery until wake-up. Interrupted sends with unknown delivery status are held for inspection to prevent duplicate messages.
- Marketplace tax invoices with a routine order heading and compact rupee totals preserve source evidence. Spending conflicts and ambiguous payments still require review. Compound questions use up to four local typed requests over one ledger snapshot. The sidebar and Trust Meter distinguish configured routes, actual extraction providers, OCR and provider errors, and show the actual daily quota window.
- Local verification exited 0 with 64 backend tests, including actual OCR on synthetic inputs, simulated Telegram webhook and Bot API, GST totals, empty category, duplicate exclusion, incoming payments, reconciliation, shared balances, quota reset and compound citations. Ruff, frontend lint, type checking and the Next.js production build passed. Seven existing OCR layouts matched 44/44 field labels without inference. The French counter sample still had an arithmetic flag.
- Git history pattern checks and exact comparisons against configured local database/provider/storage credentials returned no hits. Tracked financial fixtures and release evidence are labeled synthetic. Telegram credentials are hosted and were excluded from the exact-value comparison.


## Automatic financial verification and Telegram release

December 12, 2026, 21:22 IST. Started from `fe7ce92` on the deployed `main` branch. The existing production frontend returned HTTP 200 and the API readiness check reported configured AI, OCR and private storage before this release. [Frontend](https://receiptor-ai-xi.vercel.app) · [API readiness](https://receiptor-api.onrender.com/ready)

| Check | Result |
| --- | --- |
| Financial acceptance | Evidence-backed receipts can enter verified totals without a category. The history records source references, arithmetic availability, duplicate checks and FX acceptance. Financial conflicts stay in review. Users can correct fields afterward. |
| Payment evidence | Standalone rupee amounts use a bounded OCR crop and the payment-specific source parser. A recreated MintTransfer credit was read as INR 5,000 and excluded from outgoing spending. The exact screenshot was unavailable in the attachment. Eligible legacy screenshots can reread the stored original without model calls. |
| Telegram | A workspace-scoped outbox batches uploads, job progress, review and financial updates, reconciliation, refunds, splits, contributions, settlements, balance changes and AI usage alerts. Delivery checks the current binding and preferences. It honors quiet hours and flood-limit delays. Daily and weekly summaries run in the existing worker when Render is awake. |
| Backend and migration | `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` passed 64 tests, including synthetic image uploads and a simulated Telegram Bot API. PostgreSQL 18.7 upgraded from schema 7 to 8, preserved the legacy pairing, reapplied cleanly, enforced RLS and Data API grant restrictions, and delivered an outbox event to a test transport. Ruff lint and formatting passed. |
| Frontend | Next.js lint, type checking and production build passed. Eight isolated local Chromium journeys passed, including mobile notification preferences and authorized receipt links. |
| Layout evaluation | `scripts/dev-ocr.sh uv --directory apps/api run --frozen python ../../scripts/evaluate_document_layouts.py --synthetic-only` matched 44/44 labels across seven synthetic layouts using real OCR and zero model calls. [Redacted results](docs/evidence/release/automation-layouts.json) |

Deployment uses the existing Render and Vercel services. The production Bot API delivery path requires a paired private chat. The automated notification checks used simulated Telegram responses and exercised rate limits, restart recovery, replay, revocation and ambiguous transport outcomes.

**Hosted smoke, December 12, 2026, 21:29 IST.** Render and Vercel successfully deployed engineering revision `ca223d4` via `5579a3e`. The frontend served the notification settings bundle and API readiness reported private storage, configured AI and the Telegram outbox. A fresh synthetic workspace verified INR 45.00 of spending, preserved the INR 5,000 credit as incoming payment evidence, saved notification preferences, rejected unauthorized receipt and webhook requests, and returned the original upload byte for byte. The authorized cited answer and CSV matched the ledger fingerprint. Gemini Flash Lite recorded two successful extractions and one successful assistant request in this workspace. An earlier upload during the rollout left the amount unresolved. A repeat upload after deployment recovered both fields. The synthetic smoke workspace used no paired Telegram chat. [Redacted hosted results](docs/evidence/release/hosted-automation-smoke.json) · [Render deploy](https://dashboard.render.com/web/srv-dcelds59el5s73b56h50/deploys/dep-dcems85bedkc73c0qo70)

**Saved receipt audit follow-up, December 12, 2026, 21:32 IST.** A SQLite integration test and a separate PostgreSQL run confirmed that saved receipts previously blocked only by a missing category receive one acceptance audit across repeated worker passes. The backfill uses saved source references and avoids replaying historical Telegram alerts. Both hosts successfully deployed [`f9fc385`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/f9fc385). The saved synthetic receipt and credit, notification preferences and authorized CSV remained consistent after the backend restart. This persistence check made zero additional model calls. [Render deploy](https://dashboard.render.com/web/srv-dcelds59el5s73b56h50/deploys/dep-dcemv4lg1s2s738vvqj0)

## Local release checkpoint

December 12, 2026, 17:25 IST. GitHub confirmed `main` at [`9838a8f`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/9838a8f). Engineering checkpoints [`c1993fb`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/c1993fb) and [`d1cd9bb`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/d1cd9bb) were pushed in the same fast-forward. The owner target is December 13 at 19:30 IST and the official cutoff is 21:00 IST. [Official event and PS-02 requirements](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/problems/2)

| Gate | Result |
| --- | --- |
| A and B | Original receipt flows pass baseline and release checks. The blue-and-mint redesign was inspected on desktop, tablet and mobile viewports. The text attachment supplied the palette and hierarchy. A dashboard reference image was unavailable. |
| C | Reconciliation supports labeled payment confirmations, dated history rows, mapped CSV imports, partial payments, source comparison and incoming refund evidence linked to verified credit notes. Three sources for the same INR 850 debit produce one INR 850 expense. |
| D | Shared groups support manual and receipt-backed expenses, partial allocations, equal/exact/percentage/weighted/item splits, multiple payers, pending and confirmed settlements, advances, fund payments, reimbursements and fund returns. A group uses one original currency. |
| E and F | Installed-browser capture paths, offline reconnect shell and optional Telegram pairing are implemented. The assistant uses authorized deterministic receipt, payment and group results. Workspace and group PDF/CSV exports share their respective canonical snapshots. Live bot and physical device QA remain open. |
| G | Local preview is running at [localhost:3000](http://localhost:3000). A hosted PostgreSQL read-only connection succeeded. Hosted migration, deployments, webhook registration and judge smoke await explicit owner authorization. |
| H | Local regression, browser and synthetic smoke evidence recorded. The three-minute storyboard and submission requirements are documented. Hosted judge verification, video recording and submission remain open. |

- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 62 tests. Ruff lint/format, Next.js lint/typecheck/build and production npm audit exited 0. Playwright passed seven Chromium journeys in an isolated SQLite workspace with previously observed FX. Desktop mixed batch passed again after the PDF layout correction. A separate fresh six-file smoke used real Frankfurter USD/INR and EUR/INR rates and passed all seven assertions plus workspace isolation.
- Local PostgreSQL upgraded version 3 to 7, reapplied migrations successfully and preserved a legacy workspace. RLS and Data API grants passed checks across 21 tables. Telegram webhook and polling tests used simulated API responses. Public services and hosted migrations remain pending.
- Live Gemini matched 11/11 labels in all three risk-case arms. Single-pass used 3 calls, selective and always-verify each used 6, and all routed 3/3 cases to review. An independent live API path processed a synthetic receipt for INR 850.00, returned a cited provider-interpreted answer and exported the same fingerprint. The existing OCR regression matched 48/48 labels. OCR on six new layouts matched 35/37 labels and left one wallet amount and currency unresolved.
- Supported screenshot and bank layouts still vary. Application-level group authentication, cross-currency obligations, automated policies, budgets and recurring-expense suggestions remain outside the current release. The local preview uses OCR mode. [Screenshots, report renders and redacted verification](docs/evidence/release/README.md) · [Owner handoff](OWNER_SETUP.md) · [Submission handoff](SUBMISSION_HANDOFF.md)

## Blue-and-mint design and receipt reconciliation

December 12, 2026, 16:38 IST. Baseline revision `a4bdf69` passed all 47 original backend tests. The official deadline is December 13 at 21:00 IST and the owner target is 19:30 IST. The supplied text describes the blue-and-mint reference. No separate reference image accompanied it.

- Reworked the landing page and overview using the brief's palette and editorial typography. The dashboard puts verified spending, open reviews, trends and a category donut together. The receipt source pane retains the original evidence and workflow. [Desktop and mobile evidence](docs/evidence/blue-mint/README.md)
- Migration 4 adds protected transaction imports and append-only reconciliation decisions. Payment confirmations and dated history rows preserve page and amount evidence. Bounded CSV import supports column mapping, date order, signed amounts, and replay detection. A successful debit linked to a receipt changes payment coverage and the unlinked balance. It contributes no additional merchant spending. Failed, pending, incoming, contradictory and ambiguous entries stay visible for review.
- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 49 tests. The three-source debit and a partial-payment case used real local OCR and the authorized API with synthetic data. Ruff, Next.js lint, typecheck and build passed. Three browser journeys passed during the first visual run. The fourth hit the longstanding local preview's workspace-creation throttle. Follow-up browser checks use an isolated database.
- Remaining at this checkpoint are follow-up browser evidence for reconciliation, group splits and settlements, Telegram, PWA, release verification and owner-authorized hosting. Provider keys are configured without changes to billing. Account-specific residual quotas were unavailable to the app. The default app caps remain 16 calls per workspace and 40 per service day. The previous always-verify benchmark used five extra calls and matched the same number of labeled fields.

## Local review workstation and PDF statement

December 12, 2026, 15:47 IST. Engineering revisions [`88fa534`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/88fa534) and [`c89c71a`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/c89c71a).

- **Financial evidence** preserves physically distinct same-rate charges while deduplicating the OCR/text-layer views of the same row. Regression cases cover VAT slabs, printed aggregates and accounting-style foreign refunds. French-first crops recovered the bistro’s printed EUR 1.95 VAT from its original source region. The previous OCR reading is retained.
- **Provider and job visibility** shows workspace call counts and caps, the service cap status and safe processing error messages. Polling speeds up during processing, backs off on failures, pauses in hidden tabs and refreshes when visible. One baseline live comparison found no gain from 10 calls with always-verify versus 5 calls with single-pass or selective verification. A separate live mismatch run flagged the receipt in every arm.
- **Local product** includes the refreshed landing example, responsive Overview, independently scrolling review panels on desktop, zoom and rotation with real evidence, review-only filtering, save-and-next and mobile camera capture. The PDF uses the same snapshot as CSV, with period, fingerprint, tax, refunds, review items and source references. The 24-row layout fixture rendered in three pages.
- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 47 passed. Ruff lint and format checks, Next.js lint, typecheck, production build and production dependency audit exited 0. Playwright exited 0 with four Chromium journeys at desktop, tablet and mobile sizes. Local smoke exited 0 with six synthetic files, real historical FX, isolation and PDF/CSV snapshot parity. [Checks and screenshots](docs/evidence/review-statement/README.md)
- [Local production preview](http://localhost:3000) runs in local OCR mode. The public gate awaits owner authorization, a production PostgreSQL URI and Render/Vercel configuration. Hosted cold starts and judge workflows are pending. Payment reconciliation follows the hosted core gate. PWA installation, Telegram ingestion, business extensions and the demo recording remain open. [Run commands](README.md#run-locally) · [Deployment guide](docs/DEPLOYMENT.md)

## Tax verification and analytics checkpoint

December 12, 2026, 12:06 IST. Implementation revisions [`def4b18`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/def4b18) and [`77ee0d0`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/77ee0d0).

- The extractor now preserves printed aggregates, individually supported tax amounts and rates, and Decimal-derived tax. The independent exclusive GST receipt reconciled INR 1,000.00 + INR 90.00 + INR 90.00 to INR 1,180.00. The inclusive receipt reconciled INR 809.52 of net taxable value and INR 40.48 of included tax to INR 850.00. Persisted receipts can be reevaluated from their saved source lines. Corrections retain evidence provenance and before/after values in the audit history.
- Overview and Insights share a reporting scope and canonical Decimal snapshot with the expense ledger, proofs, assistant and CSV. Verified refunds reduce net spending, and the category donut uses verified purchases. A verified tax contribution requires a supported or user-confirmed amount and valid historical FX. The CSV reconciles both spending and known tax, including per-type FX rounding.
- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 45 passed. Tests cover partial and conflicting taxes, aggregate duplication, inclusive treatment, discount and rounding, legacy receipts, review corrections, date filtering, duplicate decisions, refunds, FX-pending exclusions and report parity. The cross-currency rounding regression used a controlled FX response. Ruff lint and formatting checks exited 0.
- Frontend lint, typecheck, production build and production dependency audit exited 0. Playwright exited 0 with four Chromium journeys against the loopback production build using the local OCR database. Screenshots at 1440×900, 820×1180 and 390×844 were inspected. [Browser evidence](docs/evidence/tax-analytics/README.md)
- The local synthetic smoke exited 0 with all six judge-style actions, workspace isolation and real Frankfurter USD/INR and EUR/INR responses. Five independent synthetic samples and two follow-up uploads used seven live Gemini `gemini-3.1-flash-lite` extractions and two targeted rereads. The French VAT reading stayed unresolved after OCR misread the printed amount. Both live runs matched the verified spending, known tax and CSV fingerprint. [Redacted results](docs/evidence/tax-analytics/README.md)
- An initial browser run inherited the configured live provider and private Storage on restart. Four synthetic documents reached the private bucket, and the usage log recorded three successful extracts and one reservation. The local OCR service was restored and browser tests now check the mode before submitting fixtures. The successful browser run used local storage.
- Review the production build at [localhost](http://localhost:3000). The public release gate and hosted cold-start checks remain pending owner authorization. [Local run commands](README.md#run-locally) · [Deployment guide](docs/DEPLOYMENT.md)

## Previous checkpoint

Checkpoint 2026-12-12 11:16 IST. The December 13 submission cutoff is 21:00 IST with an owner target of 19:30 IST. [Official rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules)

Engineering revision [`df2c500`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/df2c500). [Authorized source](https://github.com/ashutosh-tanguria/edvince-hackathon)

| Gate | State | Evidence |
| --- | --- | --- |
| G0 feasibility | Live Gemini and Groq verified. | Gemini `gemini-3.1-flash-lite` processed four feasibility fixtures including scanned PDF and Japanese receipt. Groq `qwen/qwen3.8-27b` completed the live fallback. OpenRouter generation received HTTP 429. |
| G1 vertical slice | Local SQLite and PostgreSQL verified; private hosted Storage verified. | PostgreSQL 18.7 and the API restarted with the synthetic snapshot intact. A live integration run used local SQLite, Gemini, Supabase Storage and Frankfurter. The hosted PostgreSQL URI is incomplete. |
| G2 money and review | Local verified. | Decimal validation, real historical FX, duplicate exclusions, and amount correction and recalculation tested. CSV includes reporting scope, validation, FX provenance and related duplicate IDs. |
| G3 agent and assistant | Live extraction, rereads and cited question verified. | Private-storage app run used a generated JPG, one live Gemini assistant answer, source citation and a CSV from the same snapshot. |
| G4 public P0 | Local production frontend verified. Hosted gate pending. | Previous production Chromium journeys passed on desktop, tablet and mobile. The owner confirmed Render and Vercel projects are pending. |
| G5 evaluation and Chaos Pack | Local OCR and live Gemini paired benchmark complete. | Gemini matched 46/48 labeled fields on 11 synthetic fixtures using 11 primary calls and five targeted rereads. OpenRouter did not return a successful extraction. |
| G6 payment extensions | Source exclusion regression verified; reconciliation follows public P0. | Real OCR identifies supplied confirmation and mixed debit/credit/status history. Both remain held outside spending. Row extraction and linking remain open. |
| G7 release | Source updated. Public verification and owner submission pending. | Deployment commands, smoke script, demo storyboard and required owner actions are in the handoff. |

## Checks recorded at this checkpoint

- `DATABASE_URL=sqlite:///:memory: PUBLIC_MODE=false scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 27 passed after integration and payment source classification fixes. Ruff lint and formatting passed.
- The initial live run exposed a Gemini constrained-schema error. Removing decoder numeric and length bounds while retaining Pydantic validation resolved it. A subsequent unavailable-primary catalog probe routed to real Groq extraction. A separate OpenRouter-only probe exited 1 after HTTP 429 and took the OCR path.
- The first full live benchmark caught a missed inconsistency when Gemini omitted breakdown metadata. A deterministic source-backed correction now detects the mismatch even on the single-pass route. The targeted live rerun kept INR 580.00 printed, flagged the difference, and routed the receipt to review.
- The configured Supabase URL originally included `/rest/v1`, which sent Storage requests to PostgREST. Normalization corrected the endpoint. The server key authenticated, the private `receipts` bucket was created, and a test uploaded, retrieved and cleaned up its synthetic object. The authenticated download matched all 42,875 bytes and the anonymous public URL rejected the request.

## Earlier local evidence

- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 22 passed. Ruff format and lint, Next.js lint and typecheck, and production build exited 0. The production npm audit reported zero vulnerabilities.
- `npm --prefix apps/web run test:e2e` exited 0 with three passed using local Chromium headless shell 1255 via `RECEIPTOR_CHROMIUM_EXECUTABLE`. The first default launch returned exit 1 because this Playwright install expected Chromium 1259. The successful run covered 1440×900, 820×1180 and 390×844 and includes original download, evidence review, the Chaos Pack guide, citations, export and refresh.
- `scripts/smoke.py --synthetic-only --cleanup` exited 0 on PostgreSQL with six judge-style checks, six files, real USD and EUR historical FX, another-workspace access rejection, exact original bytes, corrected totals and CSV reconciliation. A separate stop/start check verified the original, preview, guest token, total and fingerprint after restarting PostgreSQL and the API.
- The smoke also exited 0 against the running local SQLite preview with `--web http://localhost:3000`, including frontend access and CORS.
- PostgreSQL applied schema migrations 1–3. Twelve app tables had row-level security and none gave `SELECT` to the three test Data API roles. Backend tests exercised upload, fetch and deletion using a Supabase HTTP double and tested rejection of a public bucket.
- `scripts/evaluate.py --mode ocr --synthetic-only` exited 0. `scripts/evaluate.py --mode discover` returned exit 1 with zero configured routes and zero inference calls. The source fixture hashes passed. [Evidence](docs/evidence/README.md)

## Local rehearsal and remaining release gate

The production build serves a loopback [local demo](http://localhost:3000). Open **Try the Chaos Pack** and follow the source review cards. The API runs in local OCR mode with a separate SQLite preview database. Commands to reproduce the app are in the README.

The remaining inputs are the full Supabase PostgreSQL Session pooler URI in `.env`, and the Free Render and Hobby Vercel services in the owner accounts. Apply migrations and run hosted smoke with `--require-hosted` once both URLs are ready. Docker build/run, public cold start and final submission remain open. [Owner setup](OWNER_SETUP.md), [Deployment guide](docs/DEPLOYMENT.md), [Submission handoff](SUBMISSION_HANDOFF.md)
