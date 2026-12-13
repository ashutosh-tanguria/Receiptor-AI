<p align="center">
  <img src="apps/web/public/receiptor-192.png" width="72" height="72" alt="Receiptor AI app icon">
</p>

<h1 align="center">Receiptor AI</h1>

<p align="center"><strong>Capture anything. Reconcile everything. Split fairly.</strong></p>
<p align="center">Turn receipts, invoices, payment screenshots and statement rows into a verified expense ledger with the source evidence attached.</p>

<p align="center">
  <a href="apps/web/package.json"><img src="https://img.shields.io/badge/Next.js_16-111827?style=flat-square" alt="Next.js 16"></a>
  <a href="apps/api/pyproject.toml"><img src="https://img.shields.io/badge/FastAPI-0F766E?style=flat-square" alt="FastAPI"></a>
  <a href="apps/api/receiptor/pipeline.py"><img src="https://img.shields.io/badge/LangGraph-1D4ED8?style=flat-square" alt="LangGraph"></a>
  <a href="#evaluation-and-engineering-evidence"><img src="https://img.shields.io/badge/78_backend_tests_passed-047857?style=flat-square" alt="78 backend tests passed"></a>
  <a href="#evaluation-and-engineering-evidence"><img src="https://img.shields.io/badge/10_Chromium_journeys_passed-047857?style=flat-square" alt="10 Chromium journeys passed"></a>
</p>

<p align="center"><strong>Ashutosh Tanguria · IIT Kharagpur · Solo participant</strong><br>
Edvinci AI Hackathon 2026 · AI for Work · PS-02</p>

## Live demo and presentation

**[Open live app](https://receiptor-ai-xi.vercel.app)** · **[Demo video and supporting materials on Google Drive](https://drive.google.com/drive/folders/1gNxA2j5anT1WJHPQ6N3iYsM6FHsN22h1?usp=sharing)** · [GitHub repository](https://github.com/ashutosh-tanguria/Receiptor-AI)

[API readiness](https://receiptor-api.onrender.com/ready) · [API health](https://receiptor-api.onrender.com/health) · [Official PS-02 brief](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/problems/2) · [Competition](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026)

The demo recording is in the Drive folder. The project was submitted to the hackathon. The final presentation, `Receiptor-AI.pdf`, is currently available in the author's local checkout.

[Features](#implemented-features) · [Screenshots](#product-screenshots) · [Architecture](#system-architecture) · [Release evidence](#evaluation-and-engineering-evidence) · [Run locally](#run-locally)

## Project overview

Receiptor AI is an evidence-grounded financial workspace for freelancers, treasurers and small teams. It extracts candidate fields, checks them against the document, reconciles records that refer to the same purchase, and carries the verified amount into reports, group allocations and expense claims. Each amount can be traced through the ledger to its source and review history.

> AI understands the evidence. Deterministic software protects the money. Humans resolve genuine uncertainty.

### Problem and motivation

Manual expense reporting brings together disconnected files with different currencies, tax conventions and levels of readability. OCR can recover text while leaving the meaning of a number uncertain. Multiple files can describe one purchase, shared costs create obligations between people, and companies need a record of who approved a claim.

The tested restaurant scenario has an **INR 850 receipt**, an **INR 850 UPI payment** and an **INR 850 bank transaction**. Treating them as three expenses would produce INR 2,550. Once reconciled, the canonical expenditure is **INR 850**. Each document remains available as evidence of what was charged, paid or posted. [Reconciliation workflow](docs/FINANCIAL_WORKFLOWS.md#canonical-workspace-ledger)

## Implemented features

| Workspace area | What you can do |
| --- | --- |
| Intake | Batch-upload JPEG, PNG and PDF, including scans. Track persisted jobs, retry supported failures, record a manual expense, or explore the synthetic Chaos Pack. |
| Extraction | Read eligible documents with multimodal AI and Pydantic-validated outputs. Independently collect Tesseract OCR and native PDF evidence. Use payment-specific parsing, including PhonePe light and dark layouts. |
| Verification Studio | Filter All, Needs Review, Verified and Excluded. Inspect genuine source highlights and per-field explanations, confirm or correct values, reopen a decision with **Review Again**, or reread the stored original with **Reprocess Document**. Eligible uncertain AI fields can get one targeted reread. |
| Tax and FX | Inspect printed, derived and confirmed GST, VAT and sales tax. Convert eligible expenses using historical FX and review unresolved rates or amounts. |
| Reconciliation | Detect exact repeats and review semantic candidates. Match screenshots and mapped bank CSV rows to canonical records, handle partial coverage, exclude incoming credits and link refund evidence to eligible credit notes. |
| Accounts and groups | Save a guest workspace to a permanent account. Invite members, inspect member balances, record multiple payers and split equally, exactly, by percentage, by weight or by item. Track group funds, contributions and partial or complete settlements. |
| Business claims | Submit verified expenses, evaluate policies, record manager and finance decisions, and record reimbursement. |
| Analytics and assistance | Explore spending, tax, currency, category and merchant breakdowns. Ask scoped questions with source citations and inspect OCR and provider usage in the Trust Meter. |
| Telegram and mobile | Pair a private Telegram chat to upload photos and PDFs and receive outcome alerts. Capture on mobile, install the PWA on compatible browsers, or share a file into the app for upload confirmation. The offline shell provides a reconnect screen. |
| Reports and audit history | Download workspace and group CSV and PDF statements and compatible accounting files. Trace edits, decisions and eligible totals through revisions and snapshot fingerprints. |
| Inference controls | Route requests by provider capability, configuration and availability. Cap provider use and fall back to source evidence and review when needed. |

The [release evidence](#evaluation-and-engineering-evidence) identifies the hosted checks and the local workflows that used simulated services.

## Product screenshots

<a href="docs/evidence/release/overview.jpg"><img src="docs/evidence/release/overview.jpg" width="1000" alt="Dashboard with verified spending, known tax, review activity, trends and category charts"></a>

| Mobile Verification Studio | Mobile shared expense splitting |
| --- | --- |
| <a href="docs/evidence/release/mobile-studio.jpg"><img src="docs/evidence/release/mobile-studio.jpg" width="240" alt="Receipt review with original evidence and editable fields"></a> | <a href="docs/evidence/release/mobile-split.jpg"><img src="docs/evidence/release/mobile-split.jpg" width="240" alt="Group balances and the bill-splitting editor"></a> |

The gallery uses synthetic data from a local production build. Mobile views use Chromium emulation. Account, invitation and approval flows are documented in the workflow guide and release record. [Inbox](docs/evidence/release/inbox.jpg) · [Desktop Verification Studio](docs/evidence/release/verification-studio.jpg) · [Reconciliation](docs/evidence/release/reconciliation.jpg) · [Group balances](docs/evidence/release/group-balances.jpg) · [Assistant](docs/evidence/release/assistant.jpg) · [Reports](docs/evidence/release/reports.jpg) · [Full gallery](docs/evidence/release/README.md) · [Account and business workflows](docs/FINANCIAL_WORKFLOWS.md#accounts-and-group-access)

## AI and agentic architecture

```mermaid
flowchart TD
    Prepare["Prepare bounded images or PDF pages"] --> Evidence["Collect native PDF text and Tesseract evidence"]
    Evidence --> Payment{"Recognizable payment or history?"}
    Payment -->|Yes| Context["Parse payment captions, date, direction and status"]
    Context --> Enough{"Source evidence sufficient?"}
    Enough -->|Yes| Check["Match field claims to source and validate"]
    Enough -->|"Eligible confirmation fallback"| Text["Send filtered payment claims only"]
    Enough -->|"Local evidence only"| Check
    Payment -->|No| Receipt{"Local extraction sufficient or local-only mode?"}
    Receipt -->|Yes| Check
    Receipt -->|"Eligible complex document"| Vision["Request structured vision or OCR-text extraction"]
    Text --> Check
    Vision --> Check
    Check --> Reread{"Eligible uncertain AI fields and budget available?"}
    Reread -->|Once| Verify["Reread relevant pages and recheck source matches"]
    Reread -->|No| FX["Resolve historical FX and financial eligibility"]
    Verify --> FX
    FX --> Outcome{"Unresolved financial flags?"}
    Outcome -->|Yes| Human["Hold for review in Verification Studio"]
    Outcome -->|No| Save["Persist evidence and eligible ledger result"]
    Human -->|"Audited correction, when resolved"| FX
```

LangGraph coordinates preparation, OCR, extraction, evidence matching, validation, conditional rereading and FX. PDFium extracts native text and renders bounded pages. Tesseract reads images and scans, with English, French, Hindi and Japanese language data. Evidence keeps its page and available source bounds. Pydantic constrains extraction and reread responses to typed fields. The application matches proposed values against independent evidence and runs arithmetic checks before deciding eligibility. [Pipeline source](apps/api/receiptor/pipeline.py)

Supported payments start with OCR and contextual parsing. The parser looks for transaction amounts near payment captions, uses repeated printed amounts for corroboration and treats conflicts as review flags. An eligible fallback for a recognized payment confirmation receives filtered fields without the screenshot or raw OCR. Straightforward receipts can finish locally too. For eligible AI-extracted receipts, one targeted reread can focus on uncertain fields and relevant pages. Only independent evidence can automatically support a replacement. Verification Studio gives the reviewer the original, alternatives and an audit trail for the decision.

| Provider | Routing and recorded evidence |
| --- | --- |
| Gemini | Default primary when configured. The Google Gen AI SDK handles vision and structured responses. Recorded live checks used `gemini-3.1-flash-lite`. |
| Groq | Pinned vision and text routes via HTTP, with model checks. A live fallback on `qwen/qwen3.8-27b` succeeded on one synthetic fixture. |
| OpenRouter | Pinned routes require eligible input modalities and structured response support. The adapter checks free model pricing and sends a zero price cap. Discovery passed and the recorded inference request was rate-limited. |

The provider pool prioritizes eligible vision routes for complex documents, with text fallback where supported. It persists call reservations, respects cooldowns and bounds retry attempts. Default application limits are 40 calls per UTC day across the service and 16 per workspace. Local extraction saves quota, avoids provider latency and keeps routine document evidence local to the application. The assistant can use a provider to produce a typed query plan, which server-side code scopes and evaluates. [Provider implementation](apps/api/receiptor/providers.py) · [Owner configuration](OWNER_SETUP.md)

## PhonePe OCR case study

| Private sample | Diagnosed failure | Verified local outcome |
| --- | --- | --- |
| Dark mode | The rupee glyph read as a percent sign, the header date was missed, and proposed amount, currency and date lacked independent matches. | Bounded source reads recovered the date and corroborated the printed **INR 50**. |
| Light mode | Block OCR merged the merchant and amount tokens with the icon. The claims failed independent matching. | Sparse merchant OCR and bounded amount crops corroborated the printed **INR 150**. |

Contextual parsing ignored an INR 10,000 promotion. Repeated printed amounts corroborated one payment per screenshot. Tax and subtotal stayed unknown, and both results remained held until merchant purpose was confirmed. The two confirmed payments contributed **INR 200** combined. Corrected local processing made zero AI calls. In the subsequent release, both retained **20/20** exact checks across the combined private comparison. These two examples establish a regression check for those layouts. The private originals, raw OCR, transaction identifiers and account details stay local. [Corrective release](BUILD_STATUS.md#payment-screenshot-corrective-release) · [Redacted comparison](docs/evidence/release/verification-studio-ocr.json)

## Financial correctness

- **Money and tax.** Python `Decimal`, ISO 4217 currency precision and half-up rounding preserve exact money values, original currency and converted totals. The engine reconciles available line items and tax components, including inclusive and exclusive GST. Printed totals remain visible when a derived sum disagrees. Unknown tax stays null and displays separately from explicit zero tax. Expense category is an inference until reviewed.
- **Historical FX.** Frankfurter v2 supplies historical reference rates. Each snapshot keeps the requested date, observed date, currency pair, rate and source. Same-currency identity is explicit. The default maximum lookback for a previous observation is seven days. Missing or ineligible rates keep cross-currency contributions pending. [Finance engine](apps/api/receiptor/finance.py) · [FX implementation](apps/api/receiptor/fx.py)
- **Eligibility and duplicates.** Verified spending uses supported merchant, date, currency and total, passes available arithmetic checks, and resolves applicable duplicate, payment-purpose and FX decisions. An exact repeat is excluded. Likely semantic duplicates and uncertain links remain reviewable. Pending and excluded documents stay visible with their original evidence.
- **Canonical payments.** Full references can group transfer evidence when the date, currency, amount, direction and status agree. Suggestions use the original currency, amount, normalized merchant and dates within seven days. Confirmed posted debits update the expense's payment coverage. A confirmed outgoing merchant payment can become the canonical expense when appropriate. Failed or pending payments and ordinary incoming credits remain outside spending. A verified refund credit note adjusts the ledger once, with refund payment evidence linked to it.
- **Accounting boundary.** Personal transfers, group contributions, reimbursements and internal settlements are tracked as their own events. Workspace totals, proof views, assistant answers and exports are derived from the same scoped ledger snapshot and trace back to records and audit history. [Financial workflows](docs/FINANCIAL_WORKFLOWS.md)

## Shared expenses and group collaboration

Account-enabled deployments use verified Supabase identities. A user can save an existing guest workspace in place, keeping records, splits, history and Telegram pairing. A group owner can issue a one-use, 24-hour invitation for a specific participant. Members can view the shared group, allocate eligible receipts from their own workspaces and propose contributions or settlements for confirmation. Original documents remain privately scoped.

The group engine records who paid and who owes separately. It supports multiple payers and equal, exact, percentage, weighted and item-level splits in integer minor units. Group funds record advances, eligible fund payments, reimbursements and returns. Confirmed partial and full settlements update the two members' balances. Pending transfers await confirmation.

For a **₹900** expense split equally among Asha, Dev and Mira, Asha pays ₹600 and Dev pays ₹300 at the merchant. Asha is owed ₹300, Dev is even, and Mira owes ₹300. When Mira confirms a ₹100 repayment to Asha, the outstanding balance falls to ₹200. A final ₹200 settles it. Workspace merchant expenditure stays **₹900** throughout.

Groups have one original currency. The account and collaboration workflow has simulated-identity coverage. Hosted email, OAuth and multi-user flows require separate acceptance. [Group workflow](docs/FINANCIAL_WORKFLOWS.md#accounts-and-group-access) · [Accounts release evidence](BUILD_STATUS.md#accounts-collaboration-claims-and-accounting-release)

## Corporate expense management

**Expense claim → Financial verification → Policy evaluation → Authorized decision → Reimbursement recording**

A business administrator assigns employee, manager or finance roles. Employees submit claims against verified receipts. Policy checks cover category limits, restricted categories, receipt requirements and an optional threshold for finance review. Managers record approvals or rejections and explain policy exceptions. Finance can record reimbursement following approval. Authorized reviewers see the claim's selected supporting document and the decision history.

Financial verification establishes the expense amount and source. The business decision records whether the organization approves the claim under its policies. Reimbursement moves the claim from approved to recorded as reimbursed after payment outside the application. [Business workflow](docs/FINANCIAL_WORKFLOWS.md#business-claims)

## Financial assistant and analytics

The assistant recognizes supported questions locally and can use configured AI to interpret other questions into typed intents. Server code applies workspace or group authorization and scope, then computes answers from the canonical ledger. Supported scopes include date range and reporting currency, with spending, merchants, categories, known tax, payments and group balances. A cited answer links to relevant receipt evidence. Compound questions can combine up to four supported intents over one snapshot.

Try **“What is my verified spending?”** or **“How much did I spend on food?”**. The dashboard also shows trends, merchant and category breakdowns, currency views and tax summaries. Matching scopes in Reports use the same inclusion decisions and fingerprint. [Assistant implementation](apps/api/receiptor/assistant.py) · [Hosted ledger checks](docs/evidence/release/verification-studio-hosted-browser.json)

## Telegram integration

- **Pair and capture.** Create an expiring one-use link in **Capture → Telegram** and start the bot in a private chat. Send a JPEG, PNG or PDF to the same durable intake path as web uploads. Use `/status` or `/pending` to check progress. Alerts begin with a financial outcome, review requirement or actionable failure.
- **Review and verification.** Ambiguous outgoing payments can produce a review-required alert. A held payment that becomes verified can produce a verified outcome. Use the receipt button in a browser session with authorized workspace access. `/report` retrieves the workspace CSV and `/disconnect` revokes pairing.
- **Preferences and delivery.** Choose outcome, review, failure, reconciliation, group or AI usage alerts. Quiet hours defer sends. Optional daily and weekly summaries follow the selected timezone. A persisted outbox binds each event to its private pairing, checks current preferences, deduplicates events and retries explicit transient errors and rate limits. Ambiguous sends are held as uncertain. External delivery is best effort.
- **Operating modes.** Use one local polling consumer or a hosted HTTPS webhook with Telegram's shared secret. Configure the bot in the server environment, keep polling stopped in webhook mode and use synthetic files to check the workspace outcome. Recorded hosted Bot API acknowledgements cover review and an earlier financial outcome. The latest held-to-verified transition, retries and deduplication were exercised with simulated Bot API responses. A fresh hosted transition still needs an authorized paired test chat. [Bot setup](OWNER_SETUP.md#optional-telegram-owner-setup) · [Telegram Bot API](https://core.telegram.org/bots/api)

## Reports and accounting compatibility

Workspace CSV and PDF statements use the selected ledger scope. Group CSV and PDF statements use the group allocation and transfer snapshot. Fingerprints let readers compare versions and scope across outputs. They are consistency checks.

| File export | Scope and format |
| --- | --- |
| Generic accounting CSV | Eligible ledger rows with original amounts, known tax, blank unknown tax, source references and fingerprint. |
| Zoho Books mapping CSV | Positive expenses for manual expense-field mapping. |
| QuickBooks bank-upload CSV | Three columns with negative expenses and positive refunds. |
| TallyPrime journal XML | Balanced journal vouchers for existing ledgers in the same base currency. |

These integrations are file-based. Formats were structurally checked, and hosted tests verified eligible contributions against the ledger. Imports into the named accounting applications remain unverified. [Accounting workflow](docs/FINANCIAL_WORKFLOWS.md#accounting-export)

## System architecture

```mermaid
flowchart LR
    Web["Next.js web app and PWA"] --> API["FastAPI<br/>Workspace, group and business authorization"]
    Web --> Auth["Supabase Auth"]
    API -->|"Verify account identity"| Auth
    Bot["Telegram Bot API"] -->|"Authenticated webhook or local polling"| API
    API --> DB[("PostgreSQL or local SQLite<br/>Records, jobs and notification outbox")]
    API --> Storage["Private Supabase Storage or local originals"]
    DB --> Worker["Intake worker claims persisted jobs"]
    Worker --> Storage
    Worker --> Graph["LangGraph verification"]
    Graph --> OCR["Tesseract and PDFium"]
    Graph --> Providers["Gemini, Groq and OpenRouter"]
    Graph --> FX["Frankfurter historical FX"]
    Graph --> DB
    API --> Ledger["Canonical financial engine"]
    DB --> Ledger
    Ledger --> Views["Analytics, assistant and reporting"]
    DB --> Sender["Outbox sender"]
    Sender --> Bot
```

FastAPI starts a worker that claims persisted jobs using leases. In hosted mode originals are staged before private object storage transfer. Source requests pass through FastAPI authorization. Reprocessing uses the stored original, keeps confirmed fields and prior audits, and preserves the existing ledger contribution while work is in progress. [Deployment and persistence](docs/DEPLOYMENT.md)

## Technology stack

| Layer | Tools and dependencies |
| --- | --- |
| Frontend | Next.js 16.5.1, React 19.3.1, TypeScript 6.0.3, Tailwind CSS 4, PostCSS, Recharts, Lucide, Fontsource Inter and Instrument Serif, web manifest and service worker |
| Backend | Python 3.12 runtime, FastAPI 0.167.0, Uvicorn, Pydantic 2.14.4, Pydantic Settings and python-multipart |
| Orchestration and providers | LangGraph 1.3.2, Gemini via Google Gen AI SDK, Groq and OpenRouter via HTTPX |
| Document processing | Tesseract, pypdfium2 5.15.2, Pillow, fpdf2, uharfbuzz and DejaVu and Noto fonts |
| Finance and integrations | Python `Decimal`, integer minor units, `iso4217`, Frankfurter v2 and Telegram Bot API |
| Persistence and identity | SQLAlchemy, SQLite, PostgreSQL via psycopg, Supabase Auth and private Supabase Storage |
| Testing and tooling | uv, npm, Ruff, pytest, ESLint, TypeScript checks, Playwright 1.66.0 and Chromium |
| Hosting | Vercel frontend, Render Docker API and Supabase database, authentication and object storage |

Exact application dependency pins are in the [frontend lockfile](apps/web/package-lock.json) and [backend lockfile](apps/api/uv.lock).

## Evaluation and engineering evidence

The **December 13, 2026 Verification Studio release** recorded **78 backend tests passing** and **10 Chromium journeys passing** across the initial run and targeted reruns. Frontend lint, type checking and build also passed. These are recorded release checks. [Build status](BUILD_STATUS.md#verification-studio-release)

| Check | Recorded result |
| --- | --- |
| OCR regression | The two private PhonePe screenshots matched **20/20** combined checks both before and after the latest release. On **13 synthetic layouts**, local OCR increased from **63/91 to 91/91** labeled checks with zero AI calls. The cropped wallet stayed unresolved on date and currency. The handwriting-style sample used slanted type. [Redacted OCR comparison](docs/evidence/release/verification-studio-ocr.json) |
| Hosted mixed batch | Seven checks over six synthetic files. One successful Gemini Flash Lite fallback, real USD and EUR historical FX, source privacy, corrections, citations and CSV/PDF fingerprint parity. [Hosted smoke](docs/evidence/release/verification-studio-hosted-smoke.json) |
| Hosted payment and review | Production Chromium at 390 and 1440 px verified a single INR 240 contribution after purpose confirmation. The duplicate stayed excluded. Reprocessing preserved the original, the user's correction and unknown tax and subtotal. Source authorization and CSV, PDF and accounting parity passed. Payment extraction used zero model calls. [Hosted browser checks](docs/evidence/release/verification-studio-hosted-browser.json) |
| Account, group and business permissions | Local browser journey with simulated identity exercised guest claim, invitations, roles and business access. PostgreSQL 18 migration rehearsal upgraded schema 8 to 11 and checked RLS and Data API grants for the added tables. [Accounts release](BUILD_STATUS.md#accounts-collaboration-claims-and-accounting-release) |
| Telegram | Simulated Bot API checks covered held-to-verified delivery, deduplication, retries, preferences and receipt links. Hosted records show earlier Bot API acknowledgements. [Release record](BUILD_STATUS.md#verification-studio-release) |

<details>
<summary>Earlier extraction benchmarks and reproduction commands</summary>

| Development experiment | Recorded measurement |
| --- | --- |
| Local OCR regression, 11 synthetic documents | **48/48** labeled checks, 4/11 routed to review, 53 source references and zero inference calls. [Results](docs/evidence/release/ocr-regression.json) |
| Local OCR, seven synthetic layouts | **44/44** labeled checks with zero inference calls. [Results](docs/evidence/release/automation-layouts.json) |
| Live Gemini, 11 synthetic receipts | **46/48** exact labeled fields in both arms. Single pass used 11 calls and selective verification used 16. [Combined evidence](docs/evidence/README.md) |
| Live Gemini, three risk cases | **11/11** labels and 3/3 sent to review in each arm. Single pass used 3 calls, selective used 6 and always-verify used 6. Shared primary responses brought actual requests across the experiment to 9. [Three-arm results](docs/evidence/release/live-three-arm.json) |
| Provider fallback | A live Groq fallback matched **6/6** labeled fields on one fixture. OpenRouter discovery succeeded and the recorded generation request returned **HTTP 429**. [Groq evidence](docs/evidence/live-provider-fallback.json) · [OpenRouter evidence](docs/evidence/live-openrouter-probe.json) |

Exact-match accuracy stayed the same after additional rereading in the recorded paired experiment. Each result belongs to its own development dataset.

Run these from the repository root after local setup. Free ports 3000 and 8000 before Playwright starts its isolated services.

```sh
scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q --tb=short
uv --directory apps/api run --frozen ruff check receiptor tests ../../scripts
uv --directory apps/api run --frozen ruff format --check receiptor tests ../../scripts
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
npm --prefix apps/web exec -- playwright install chromium
npm --prefix apps/web run test:e2e
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode ocr --synthetic-only
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate_document_layouts.py --synthetic-only
```

Provider discovery with `scripts/evaluate.py --mode discover` checks metadata without an inference call. The live paired experiment uses provider quota. [Evidence index](docs/evidence/README.md) · [Evaluation and provider setup](OWNER_SETUP.md)

</details>

## Run locally

Use Git, Node.js 22 and npm, Python 3.12 and uv, Tesseract with language packs, and fonts for PDF export. [Node.js](https://nodejs.org/en/download) · [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

On Debian or Ubuntu:

```sh
sudo apt-get update
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra \
  tesseract-ocr-hin tesseract-ocr-jpn fonts-dejavu-core fonts-noto-core fonts-noto-cjk
```

```bash
git clone https://github.com/ashutosh-tanguria/Receiptor-AI.git
cd Receiptor-AI
cp .env.example .env
uv sync --project apps/api --python 3.12 --frozen
npm --prefix apps/web ci
```

Start the API and web app in separate terminals from the repository root.

```sh
scripts/dev-ocr.sh uv --directory apps/api run --frozen uvicorn receiptor.main:app \
  --host 127.0.0.1 --port 8000 --no-access-log
```

```sh
npm --prefix apps/web run dev -- --hostname 127.0.0.1
```

Open [the local app](http://localhost:3000) and check [API readiness](http://localhost:8000/ready). The default SQLite file is `.receiptor/local.sqlite3`. Source OCR, the Chaos Pack, review, ledger calculations, supported local assistant intents and exports work without AI credentials. Foreign-currency lookups use the online Frankfurter API.

<details>
<summary>Environment and account configuration</summary>

| Setting | Configuration |
| --- | --- |
| `DATABASE_URL`, `PUBLIC_MODE` | Default to local SQLite and non-public mode. Public hosting uses PostgreSQL. |
| `FRONTEND_ORIGIN`, `NEXT_PUBLIC_API_BASE_URL` | Defaults are `http://localhost:3000` and `http://localhost:8000`. Set the exact frontend origin on the API. Put any changed public API base URL in `apps/web/.env.local`. |
| AI provider keys and model IDs | Optional. Configure the provider and model in the root `.env`. Enable `AI_FREE_TIER_CONFIRMED` after verifying eligibility and keep `AI_ALLOW_PAID_MODELS=false` for free routes. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_RECEIPTS_BUCKET` | Used by the backend for private hosted originals. Leave storage credentials blank for local originals. |
| `SUPABASE_AUTH_PUBLISHABLE_KEY` | Backend publishable Auth key for the configured Supabase project. |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Frontend account settings for the same Auth project. |
| `NEXT_PUBLIC_SUPABASE_GOOGLE` | Enable only after configuring Google OAuth and its Supabase callback. |
| `TELEGRAM_ENABLED`, `TELEGRAM_MODE`, bot credentials | Optional server-side configuration. To start the local consumer, run `scripts/dev-ocr.sh uv --directory apps/api run --frozen python -m receiptor.telegram_poll`. |

[Environment template](.env.example) · [Owner setup](OWNER_SETUP.md) · [Deployment and account setup](docs/DEPLOYMENT.md#enable-permanent-accounts-on-the-existing-supabase-project)

</details>

### Try the included demo

1. Choose **Try the Chaos Pack**, then inspect a cropped receipt and its review flags in **Verification Studio**.
2. In a standard workspace, upload `clean_gst.png`, `payment_success.png` and `payment_history.png`. Import `transactions.csv` in **Reconciliation**, confirm the suggested payment link and compare coverage with the verified ₹850 total.
3. In **Shared expenses**, allocate the receipt to a group and record a partial settlement. Compare the balances with the group statement.
4. In **Assistant**, ask **“What is my verified spending?”** and open a cited receipt. Download a matching statement in **Reports**. [Bundled demo files](fixtures/samples)

## Security and privacy

- The API checks workspace access on scoped routes and checks membership or business roles on collaboration routes. The server verifies Supabase identities. Guest tokens are hashed server-side. Claiming a guest workspace revokes its guest token. Unclaimed guest workspaces expire after ten days. Account-owned workspaces survive guest expiry.
- Public hosting uses private object storage and authorizes each source preview and original-file request. PostgreSQL migrations enable RLS and remove app-table grants from Data API roles. Provider, storage and Telegram secrets stay server-side. Configured external AI providers may receive image pages, OCR-derived data or assistant prompts. Use synthetic or explicitly permitted files in the public demo.
- One-use pairing codes and invitation links are time-limited. The Telegram webhook checks its configured secret and the worker rechecks private-chat binding. Revision checks and audit events trace financial edits and decisions. CSV exports escape formula-like values, and the provider pool enforces usage limits. [Deployment controls](docs/DEPLOYMENT.md) · [Financial workflows](docs/FINANCIAL_WORKFLOWS.md#accounts-and-group-access)

## Deployment

| Service | Existing deployment |
| --- | --- |
| Vercel | Next.js project rooted at `apps/web` with the Render base URL configured. |
| Render | Docker API using the repository root as build context and `/health` for liveness. The blueprint sets `autoDeployTrigger: commit`. Readiness checks database, OCR and private storage configuration. |
| Supabase | PostgreSQL and a private receipts bucket. Supabase Auth powers accounts where the publishable-key and email settings are enabled. Current migrations run through schema **11**. Verification Studio used the existing schema. |

The services are linked to the renamed GitHub repository. Render Free can sleep, adding cold-start time and deferring job and notification delivery until wake-up. Provider, hosting and email quotas depend on the configured plans. Deployment and migration commands are in the owner guide. [Render blueprint](render.yaml) · [Deployment guide](docs/DEPLOYMENT.md) · [Render Free behavior](https://render.com/docs/free#spinning-down-on-idle)

## Known limitations and next validation

- Unreadable or unusual document layouts and ambiguous payment purpose can require review. Recorded extraction scores come from small development datasets.
- Statement imports accept up to 50 rows per batch. Live bank and card feeds and live accounting synchronization are outside the current release. Named accounting imports still need validation.
- Groups settle in one currency. Hosted account email, OAuth and multi-user collaboration still need end-to-end validation with authorized accounts.
- Mobile browser flows use emulation in the release evidence. Physical-device PWA installation and share behavior still need testing. Offline mode provides a reconnect screen.
- A fresh hosted Telegram review-to-verified delivery still needs a paired test workspace. Render sleep and external provider limits can delay work. [Release evidence and remaining checks](BUILD_STATUS.md#verification-studio-release)

## Repository structure

```text
apps/api/receiptor/    API, extraction graph, worker, financial logic and storage
apps/api/tests/        Backend regression tests
apps/web/app/          Next.js workspace, review, reconciliation and reporting
apps/web/public/       App icons, manifest, service worker and offline shell
apps/web/tests/        Chromium browser journeys
docs/                 Workflows, deployment guide and release evidence
fixtures/             Synthetic documents, bank CSV and expected fields
scripts/              Local OCR wrapper, smoke checks and evaluation scripts
specs/                Product requirements and release checklists
reference/            Planning blueprint and sources
BUILD_STATUS.md        Engineering checkpoints and measured evidence
OWNER_SETUP.md         Provider, account and Telegram configuration
SUBMISSION_HANDOFF.md  Release handoff and demo walkthrough
render.yaml           Render blueprint
```

## Author, credits and AI assistance

**Ashutosh Tanguria · IIT Kharagpur** built Receiptor AI as a solo project for the **Edvinci AI Hackathon 2026**. The project received extensive assistance from ChatGPT, Claude and OpenAI Codex. ChatGPT and Codex supported engineering, debugging, tests, evaluation, deployment preparation and documentation. Claude supplied the initial planning blueprint. Gemini is recorded in live application inference and evaluation, alongside the documented Groq and OpenRouter routes. [Planning blueprint](reference/Claude-original-blueprint.md) · [Edvinci disclosure rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules)

The project credits the libraries listed above, Frankfurter, Supabase and the Telegram Bot API. Synthetic documents and labels come from the project fixtures and release layout challenges. Inter and Instrument Serif are distributed under the SIL Open Font License. [Source and API references](reference/SOURCES.md) · [Fixture notes](fixtures/README.md)
