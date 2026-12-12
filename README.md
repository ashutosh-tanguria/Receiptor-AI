<p align="center">
  <img src="apps/web/public/receiptor-192.png" width="72" height="72" alt="Receiptor AI app icon">
</p>

<h1 align="center">Receiptor AI</h1>

<p align="center"><strong>From receipt to report, with the evidence attached.</strong></p>
<p align="center">Verify expenses, reconcile payments, and split shared bills in one source-linked ledger.</p>

<p align="center">
  <a href="apps/web/package.json"><img src="https://img.shields.io/badge/Next.js_16-111827?style=flat-square" alt="Next.js 16"></a>
  <a href="apps/api/pyproject.toml"><img src="https://img.shields.io/badge/FastAPI-0F766E?style=flat-square" alt="FastAPI"></a>
  <a href="apps/api/receiptor/pipeline.py"><img src="https://img.shields.io/badge/LangGraph-1D4ED8?style=flat-square" alt="LangGraph"></a>
  <a href="#verification-and-benchmarks"><img src="https://img.shields.io/badge/62_backend_%C2%B7_7_browser_tests-047857?style=flat-square" alt="62 backend and 7 browser tests passed"></a>
</p>

<p align="center">
  <a href="#run-locally">Run locally</a> ·
  <a href="#see-it-in-action">Screenshots</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#verification-and-benchmarks">Benchmarks</a> ·
  <a href="#deployment-and-release-status">Deployment</a>
</p>

**Edvinci AI Hackathon 2026 · AI for Work · PS-02 · Solo project**

By **Ashutosh Tanguria, IIT Kharagpur**. [Live app](https://receiptor-ai-xi.vercel.app) · [API health](https://receiptor-api.onrender.com/health) · [Official problem statement](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/problems/2)


Verified outgoing merchant payments can be recorded directly in Verification Studio. Account-enabled deployments also support saved guest workspaces, participant invitations and a business claim review workflow. Reports generate generic accounting CSV, Zoho Books mapping CSV, QuickBooks bank-upload CSV and TallyPrime journal XML. [Workflow guide](docs/FINANCIAL_WORKFLOWS.md) · [Account setup](docs/DEPLOYMENT.md#enable-permanent-accounts-on-the-existing-supabase-project)

## Why Receiptor AI

Expense reporting often starts with a batch of photos and PDFs in different languages and currencies. A readable receipt can still leave open questions. Which tax was printed? What was the exchange rate on that date? Did the invoice and bank entry describe the same purchase? Receiptor keeps the document, suggested fields, corrections, and reporting decisions together so someone can retrace the total.

| Who it helps | A practical workflow |
| --- | --- |
| Freelancers and independent workers | Review a month of local and foreign receipts, reconcile statement entries, and export a consistent expense report. |
| Student treasurers and event organizers | Allocate shared expenses to members, track advances and reimbursements, and reconcile a group fund against its statement. |
| Travel groups and small teams | Split selected items across participants, record multiple payers and partial repayments, and check who still owes what. |

Three design choices keep the workflow auditable:

- **Evidence before inclusion.** Model claims are checked against actual PDF text or OCR lines. Unresolved fields surface in review with the original document and available evidence.
- **One merchant expense per purchase.** A receipt, payment screenshot, and statement row can corroborate one another. Linking supporting records updates payment coverage while preserving the receipt’s single spending contribution.
- **Consistent reports.** A proof drawer, spending answer, and export for the same scope trace back to one canonical snapshot. Group statements use the recorded allocation and transfer history.

## See it in action

<a href="docs/evidence/release/overview.jpg"><img src="docs/evidence/release/overview.jpg" width="1000" alt="Desktop spending overview with verified totals, known tax, review activity, trend and category charts"></a>

| Mobile Verification Studio | Mobile shared expense splitting |
| --- | --- |
| <a href="docs/evidence/release/mobile-studio.jpg"><img src="docs/evidence/release/mobile-studio.jpg" width="240" alt="Mobile receipt review with original evidence and editable extracted fields"></a> | <a href="docs/evidence/release/mobile-split.jpg"><img src="docs/evidence/release/mobile-split.jpg" width="240" alt="Mobile group balances and the bill-splitting editor"></a> |

Screenshots use synthetic data from the local production build. Mobile views were captured in Chromium emulation. [Landing](docs/evidence/release/landing.jpg) · [Inbox](docs/evidence/release/inbox.jpg) · [Reconciliation](docs/evidence/release/reconciliation.jpg) · [Group balances](docs/evidence/release/group-balances.jpg) · [Assistant](docs/evidence/release/assistant.jpg) · [Reports](docs/evidence/release/reports.jpg) · [PDF statements](docs/evidence/release/statements.jpg) · [Full gallery](docs/evidence/release/README.md)

## Implemented features

| Workspace area | What you can do |
| --- | --- |
| **Inbox and capture** | Batch-upload JPG, PNG and PDF receipts, including scanned and multilingual inputs. Take a photo on supported phones, track queued jobs, retry supported failures, create a manual expense, or explore the synthetic Chaos Pack. |
| **Verification Studio** | Inspect the original and page previews with zoom and rotation, follow source highlights, review per-field confidence and reasons, and correct fields with revision history. Flag unreadable or missing values, arithmetic mismatches and duplicate candidates. |
| **Tax and currency** | Review GST, VAT and sales-tax components with printed, derived and confirmed values kept visible. Convert supported expenses and tax contributions at historical rates. Review stale or missing rates and retry FX lookup. |
| **Ledger and insights** | Filter by period and reporting currency, compare verified and provisional spending, and inspect merchant, category, tax and currency breakdowns, trends and the daily heatmap. Check recorded model usage in the Trust Meter and switch between light and dark themes. |
| **Payment reconciliation** | Review supported payment confirmations and dated history screenshots, preview mapped statement CSV imports, and confirm, reject or unlink payment matches. Track partial debits or link explicit refund evidence to a verified credit note. |
| **Shared expenses** | Allocate verified receipts or manual expenses to groups. Split equally, by exact amounts, percentages, weights or selected items. Record multiple payers, advances, fund-funded payments, reimbursements, returns, and pending or confirmed settlements. |
| **Assistant and reports** | Ask scoped spending, payment and group questions with receipt references where applicable. Download workspace or group CSV and PDF statements with snapshot fingerprints. |
| **Mobile and Telegram** | Use a phone file picker or compatible installed-browser share target. The offline shell shows a reconnect screen. Private Telegram pairing supports document capture, financial notifications, group balances and authorized workspace CSV delivery. |

## Architecture

```mermaid
flowchart LR
    Web["Next.js workspace and web share target"] --> API["FastAPI workspace API"]
    Webhook["Telegram webhook"] --> API
    Polling["Local Telegram polling consumer"] --> DB
    API --> DB[("SQLite or PostgreSQL")]
    API --> Storage["Local source blobs or private Supabase Storage"]
    DB --> Worker["Durable intake worker"]
    Worker --> Graph["LangGraph verification workflow"]
    Graph --> Providers["Gemini, Groq or OpenRouter"]
    Graph --> FX["Frankfurter v2 historical rates"]
    Graph --> DB
    API --> Snapshot["Canonical workspace and group views"]
    DB --> Snapshot
    Snapshot --> Output["Insights, proofs, assistant, CSV and PDF"]
```

FastAPI starts a worker that claims persisted jobs using leases. The browser and Telegram feed the same intake path. SQLite stores originals locally by default. With private object storage enabled, originals are staged before transfer to Supabase, and the API authorizes preview and download requests. Workspace analytics, assistant answers and exports use server-side calculations. The assistant can use a provider to interpret a question into a typed query plan. The application scopes the query and computes the result. [Financial workflows](docs/FINANCIAL_WORKFLOWS.md)

### LangGraph workflow and selective verification

```mermaid
flowchart TD
    Prepare["Prepare bounded images or PDF pages"] --> OCR["Collect native PDF text and OCR evidence"]
    OCR --> Extract["Generate schema-validated claims or use local extraction"]
    Extract --> Match["Match claims to independent source lines"]
    Match --> Validate["Check fields, tax and arithmetic"]
    Validate --> Route{"Reread warranted and available?"}
    Route -->|"Yes, once"| Verify["Request only uncertain fields and relevant pages"]
    Verify --> Recheck["Re-match proposals and validate again"]
    Route -->|"No"| Review{"Unresolved flags?"}
    Recheck --> Review
    Review -->|"Yes"| Queue["Flag for human review"]
    Review -->|"No"| FX["Resolve historical FX"]
    Queue --> FX
    FX --> Save["Persist evidence and financial result"]
```

The selective strategy considers unresolved fields, tax conflicts and total mismatches after the first validation. A successful reread can replace a field only when independent evidence supports the new value. Uncorroborated rereads can remain as alternatives for review. The graph allows at most one targeted reread per receipt. The benchmark runner also supports single-pass and always-verify strategies for comparison. [Pipeline source](apps/api/receiptor/pipeline.py)

### Provider routing

| Adapter | Role and eligibility |
| --- | --- |
| **Gemini** | Default primary provider when configured. The Google Gen AI SDK handles vision and structured responses. Recorded live extraction and assistant checks used `gemini-3.1-flash-lite`. |
| **Groq** | Supports pinned vision and text routes via HTTP. Discovery checks active status and model limits. A live fallback using `qwen/qwen3.8-27b` succeeded on one synthetic fixture. |
| **OpenRouter** | Supports pinned vision and text routes via HTTP. The adapter checks supported input modalities and structured-response capability, requires a `:free` model with zero catalog pricing, and sends a zero price cap. Discovery passed. The recorded generation probe was rate-limited with HTTP 429. |

The pool tries eligible vision routes before OCR-text fallbacks for documents. Pydantic validates returned JSON. The pool checks pinned model metadata, observes cooldowns, applies bounded retries and reserves inference against persisted budgets. Default application limits are 40 calls per UTC day across the service and 16 per workspace per UTC day. The Chaos Pack and unconfigured local installs use source-based extraction with zero model calls. [Provider source](apps/api/receiptor/providers.py) · [Owner configuration](OWNER_SETUP.md)

## Financial correctness and security

### OCR, tax and historical FX

PDFium extracts native text and renders bounded page images. Tesseract handles scans and images with English, French, Hindi and Japanese language data. Evidence retains its source page and available bounds. The review surface distinguishes missing, weak and conflicting values from supported claims.

The finance layer uses Python `Decimal` and ISO 4217 currency precision. It reconciles line items and supported GST, VAT and sales-tax components, including test fixtures with inclusive and exclusive GST. It preserves printed values when the arithmetic disagrees and displays derived or reviewed amounts with their provenance. Frankfurter v2 supplies historical FX, with the requested date, observed date, pair and source recorded. Same-currency conversion uses an explicit identity rate. The default maximum age for a previous observation is seven days. Expenses without an eligible rate stay FX-pending. Per-receipt conversions use half-up rounding. [Finance](apps/api/receiptor/finance.py) · [FX implementation](apps/api/receiptor/fx.py) · [Frankfurter methodology](https://frankfurter.dev/methodology/)

### Payment links and group obligations

- **Payment evidence.** The importer keeps the original UTF-8 CSV privately and retains row references. A shared full transaction reference groups records when date, amount, currency, direction and status agree. Suggested receipt links use merchant, currency, amount and dates within seven days and require confirmation. Multiple posted debits can cover part or all of a verified expense. Failed or pending payments, ordinary incoming transfers and order confirmations remain outside verified spending.
- **Expense splits.** Group calculations use integer minor units. Equal, percentage and weighted splits use largest remainders with ties resolved in participant order. For example, ₹100 split three ways becomes ₹33.34, ₹33.33 and ₹33.33. Item splits assign selected lines to participants and proportionally allocate any adjustment to the receipt total. Payers and owed shares are recorded separately.
- **Transfers and funds.** A confirmed settlement updates the two participant balances by equal and opposite amounts. Pending transfers leave balances unchanged until confirmation. Group advances, fund-paid expenses, returns and reimbursements have their own cash ledger. Allocation and transfer changes carry revisions and history. The original receipt’s workspace spending contribution stays the same. [Accounting and reconciliation details](docs/FINANCIAL_WORKFLOWS.md)

### Data protection and auditability

- **Workspace boundaries.** Guest bearer credentials are held in browser session storage, hashed on the server, and checked on scoped reads and writes. PostgreSQL migrations enable row-level security and remove app-table grants from the Data API roles. Workspace deletion revokes access and schedules cleanup. Workspaces expire after ten days.
- **Private sources.** Public mode requires PostgreSQL, an HTTPS frontend origin and private Supabase Storage configuration. Provider, storage and bot keys stay server-side. Configured providers can receive bounded image pages, OCR text, or assistant prompts. Use synthetic or explicitly permitted documents for evaluation.
- **Traceable changes.** Mutations use revision checks, request keys where applicable, and persisted history. Report fingerprints identify the underlying scope and record revisions. CSV exports escape formula-like text fields. Confidence ratings are heuristic.
- **Capture boundaries.** Telegram pairing uses expiring one-time codes and checks private-chat bindings and update IDs. The webhook verifies the configured Telegram secret. The service worker caches a public reconnect page. Compatible share-target intake holds the file temporarily in memory until the user confirms upload.

## Run locally

Install Git, Node.js 22 and npm, Python 3.12 and uv, Tesseract with the four language packs, and fonts for PDF export. [Node.js](https://nodejs.org/en/download) · [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

On Debian or Ubuntu, install the OCR and font packages:

```sh
sudo apt-get update
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra \
  tesseract-ocr-hin tesseract-ocr-jpn fonts-dejavu-core fonts-noto-core fonts-noto-cjk
```

Clone the repository and install the locked dependencies:

```sh
git clone https://github.com/ashutosh-tanguria/edvince-hackathon.git
cd edvince-hackathon
cp .env.example .env
uv sync --project apps/api --python 3.12 --frozen
npm --prefix apps/web ci
```

Start the API and web app in separate terminals from the repository root:

```sh
# Terminal 1
scripts/dev-ocr.sh uv --directory apps/api run --frozen uvicorn receiptor.main:app \
  --host 127.0.0.1 --port 8000 --no-access-log
```

```sh
# Terminal 2
npm --prefix apps/web run dev -- --hostname 127.0.0.1
```

Open [http://localhost:3000](http://localhost:3000) and check API readiness at [http://localhost:8000/ready](http://localhost:8000/ready). The default OCR workspace stores data in `.receiptor/local.sqlite3`. Local API documentation is available at `/docs`. The included sample flow needs no provider credentials. Lookups for foreign-currency receipts use the online Frankfurter API.

### Environment configuration

| Setting | How to configure it |
| --- | --- |
| `DATABASE_URL`, `PUBLIC_MODE` | Leave the URI blank and public mode off for local SQLite. Use a complete PostgreSQL URI for authorized public hosting. |
| `FRONTEND_ORIGIN`, `NEXT_PUBLIC_API_BASE_URL` | Defaults are `http://localhost:3000` and `http://localhost:8000`. Set the exact browser origin in the root `.env`. If the API URL changes, put only the public base URL in `apps/web/.env.local`. |
| Provider API keys and model IDs | Set `GEMINI_API_KEY` and `GEMINI_MODEL`, or the corresponding Groq or OpenRouter key and vision/text model settings. Enable `AI_FREE_TIER_CONFIRMED=true` once account eligibility is verified. Keep `AI_ALLOW_PAID_MODELS=false`. Adjust provider order and call caps in `.env`. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_RECEIPTS_BUCKET` | Leave storage credentials blank for local originals. Authorized public mode requires a private bucket and a server-side key. |
| `TELEGRAM_ENABLED`, `TELEGRAM_MODE`, bot credentials | Telegram is disabled by default. Configure the bot in the root `.env` and follow the pairing steps below. |

See the full [environment template](.env.example) and [owner setup guide](OWNER_SETUP.md).

### Try the demo

1. Choose **Try the Chaos Pack**, then open a cropped receipt in **Verification Studio** and compare the review flags with the source.
2. Start a standard workspace. Upload `clean_gst.png`, `payment_success.png` and `payment_history.png`, then import `transactions.csv` in **Reconciliation**. Confirm the suggested link and compare payment coverage with the verified ₹850 spending total.
3. Create a group in **Shared expenses**, allocate the receipt and record a partial settlement. Compare the group balances with the group CSV or PDF.
4. In **Assistant**, ask **How much did I spend on food?** and open a cited receipt. In **Reports**, download the workspace statement and compare the snapshot fingerprint. [Bundled sample files](fixtures/samples)

### Financial verification

Receiptor automatically verifies an eligible expense when the merchant, date, currency and printed total have independent OCR or PDF evidence, available arithmetic checks pass, duplicate decisions are resolved and a valid historical rate is available. A missing breakdown is labeled unavailable. Conflicting amounts and genuinely ambiguous claims stay in review. LangGraph can request one targeted model reread. A replacement needs independent source evidence.

Category and tax have their own status. A receipt may be financially verified with an inferred category or appear under **Uncategorized**. Missing tax stays unknown. **Verification Studio** shows the acceptance reason and evidence in the receipt history, and accepts audited corrections. Confirmations and transaction histories remain payment evidence. Incoming credits stay outside spending, and a confirmed link to a refund credit note never reduces the ledger twice. Older unresolved payment screenshots can use **Reread payment source** to run the updated OCR on the saved original.

### Telegram notifications

Open **Capture → Telegram notifications** to choose financial outcomes, review alerts, processing failures, reconciliation, shared expenses or AI usage alerts. The bot stays quiet during intake and processing. Spending summaries are opt-in. Spending summaries use the selected workspace reporting period and deliver daily at 09:00 or weekly on Mondays at 09:00 in the selected time zone. Quiet hours defer delivery. Delivery resumes when Render wakes and catches up with one current summary per due workspace. [Render Free hosting behavior](https://render.com/docs/free#spinning-down-on-idle)

The Telegram delivery loop sends committed outcomes from web, mobile and Telegram capture, shared expenses and reconciliation. Each receipt outcome keeps its own Telegram message and receipt button. The PostgreSQL outbox binds notifications to the original private pairing, uses stable event IDs, checks revocation and current preferences before sending, and retries explicit transient failures and Telegram flood limits. An interrupted or ambiguous send is marked uncertain because Telegram does not offer sender-provided idempotency keys. Links use the app's normal workspace authorization. A receipt link opens the record in a browser session that already has its workspace access. [Telegram Bot API](https://core.telegram.org/bots/api#sendmessage)

Use `/start` to pair, `/help` for commands, `/status [receipt]` and `/pending` for processing or review, `/summary` for spending, `/groups` and `/balances` for shared expenses, `/report` for the workspace CSV, `/notifications` for preferences and `/disconnect` to revoke the pairing. AI usage alerts report the applicable daily workspace or service call cap and its midnight UTC reset. The Trust Meter shows recorded extraction providers, OCR-only documents and unsuccessful provider attempts.

### Telegram BotFather setup

1. Open [@BotFather](https://t.me/BotFather), run `/newbot`, and choose a bot name and username. Put the token in the ignored root `.env` as `TELEGRAM_BOT_TOKEN`. Set `TELEGRAM_BOT_USERNAME` without the leading `@`.
2. Set `TELEGRAM_ENABLED=true` and `TELEGRAM_MODE=polling`. Start or restart the API with those settings. Run one polling consumer alongside it, using the same root `.env` and database:

   ```sh
   scripts/dev-ocr.sh uv --directory apps/api run --frozen python -m receiptor.telegram_poll
   ```

3. In a standard workspace, open **Capture → Telegram**, create a pairing link, and press **Start** in the private bot chat within ten minutes.
4. Send a synthetic JPG, PNG or PDF. Open the queued notification or check processing with `/status`, inspect the workspace in the browser, and use `/report` for the workspace CSV. Disconnect from the chat with `/disconnect` or revoke pairing from the web workspace.

For authorized HTTPS hosting, stop polling before switching to webhook mode. Configure `TELEGRAM_WEBHOOK_SECRET` and register `/api/telegram/webhook` with the matching Telegram secret token. The hosted rollout preserves the existing bot registration and pairing. [Owner bot setup](OWNER_SETUP.md#optional-telegram-owner-setup) · [Telegram Bot API](https://core.telegram.org/bots/api)

## Technology stack and repository structure

| Layer | Tools and dependencies |
| --- | --- |
| Web | Next.js 16, React 19, TypeScript, Tailwind CSS 4, PostCSS, Recharts, Lucide, Fontsource Inter and Instrument Serif, web manifest and service worker |
| API and AI | Python 3.12, FastAPI, Uvicorn, Pydantic and Pydantic Settings, python-multipart, LangGraph, Google Gen AI SDK, HTTPX for provider APIs |
| Documents and accounting | Tesseract, pypdfium2/PDFium, Pillow, `Decimal`, `iso4217`, Frankfurter v2, fpdf2, uharfbuzz, DejaVu and Noto fonts |
| Persistence and delivery | SQLAlchemy, SQLite, PostgreSQL with psycopg, private Supabase Storage, Telegram Bot API, Docker, Render and Vercel deployment configuration |
| Build and tests | uv, npm, Ruff, pytest, ESLint, TypeScript checks, Playwright and Chromium |

```text
apps/api/receiptor/   FastAPI, job worker, extraction graph, storage and accounting
apps/api/tests/       Backend, provider, ledger, group and Telegram regression tests
apps/web/app/         Next.js workspace, review, capture, analytics and reports
apps/web/public/      Offline shell, service worker and app icons
apps/web/tests/       Playwright browser journeys
fixtures/            Original synthetic documents, bank CSV and expected fields
scripts/             Local OCR wrapper, smoke tests and benchmark runners
docs/                 Financial workflows, deployment instructions and evidence
specs/                Product requirements and release checklists
reference/            Planning blueprint and source register
render.yaml          Render blueprint with automatic deploys disabled
```

Dependency versions are pinned by the [frontend lockfile](apps/web/package-lock.json) and [backend lockfile](apps/api/uv.lock).

## Verification and benchmarks

The financial verification and Telegram release passed **64 backend tests**, **eight Chromium journeys**, frontend lint, type checking and production build, and a PostgreSQL migration from schema 7 to 8. A live Render and Vercel smoke verified spending, credit exclusion, notification preference authorization, private originals, a cited Gemini answer and matching CSV. Bot delivery, replay and rate limits were exercised with a simulated Telegram API. [Build status](BUILD_STATUS.md) · [Hosted smoke evidence](docs/evidence/release/hosted-automation-smoke.json)

Release verification on **December 12, 2026** passed **62 backend tests** and **seven Chromium journeys**. Next.js lint, type checking and production build, Ruff lint and format checks, and the production npm audit completed successfully. A fresh checkout also passed locked dependency installation, the 62 backend tests, and frontend lint, type checking and build. The fresh six-file API smoke passed seven assertions plus workspace isolation and retrieved live USD/INR and EUR/INR observations. The browser suite used isolated local OCR with previously observed FX. Telegram pairing, polling, webhook authentication and replay tests used simulated Bot API responses. [Release evidence](docs/evidence/release/README.md) · [Fresh smoke results](docs/evidence/release/fresh-smoke.json)

| Evaluation | Actual result |
| --- | --- |
| Existing OCR regression over 11 synthetic documents | **48/48** labeled checks, **4/11** routed to review, **53** source references resolved, **0** inference calls. |
| Seven synthetic layouts, local OCR | **44/44** labeled checks with zero inference calls, including the previously unresolved wallet amount and a recreated INR 5,000 incoming credit. |
| Live Gemini development benchmark over 11 synthetic receipts | **46/48** exact labeled fields in both arms. Single-pass used **11** calls and selective used **16**. |
| Live Gemini comparison on three risk cases | Each strategy matched **11/11** labels and routed **3/3** to review. Single-pass used **3** calls, selective **6**, and always-verify **6**. The arms shared primary replies, yielding **9** actual requests. |
| Live Gemini API smoke | **Two actual requests** extracted a synthetic ₹850 receipt and interpreted a cited question. The answer and CSV matched the workspace fingerprint. |
| Live Groq fallback and OpenRouter probe | Groq matched **6/6** labeled fields on one fallback fixture. OpenRouter discovery succeeded and the recorded generation request returned **HTTP 429**. |

These are synthetic development measurements. The additional rereads produced the same labeled accuracy on the measured cases. Local PostgreSQL migration testing upgraded schema 3 to 7, preserved an existing workspace, and checked row-level security and Data API grants across **21 tables**. Separate live Supabase Storage tests verified private upload/download and anonymous denial. The configured hosted database passed a read-only connection probe. [OCR regression](docs/evidence/release/ocr-regression.json) · [Layout challenge](docs/evidence/release/layout-challenge.json) · [Three-arm comparison](docs/evidence/release/live-three-arm.json) · [Live API smoke](docs/evidence/release/live-api-smoke.json) · [Provider and storage evidence](docs/evidence/README.md)

Reproduce the local checks from a fresh local clone. Free ports 3000 and 8000 first so Playwright can start its own local OCR API and production frontend.

```sh
scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q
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

For a configured provider, `scripts/evaluate.py --mode discover` checks model metadata without spending inference calls. The documented paired benchmark spends real provider quota. [Evaluation commands and account requirements](OWNER_SETUP.md)

## Deployment and release status

1. Prepare a private Supabase bucket and PostgreSQL connection. Apply the versioned schema with `uv --directory apps/api run --frozen python -m receiptor.migrate` at authorized setup or let the API apply it on first startup.
2. Configure the Render API using [render.yaml](render.yaml) or the [API Dockerfile](apps/api/Dockerfile). Set server secrets and `PUBLIC_MODE=true`. The blueprint enables automatic deploys from the linked branch. Startup applies the additive notification migration (version 8).
3. Configure the Vercel frontend with `apps/web` as its root and set `NEXT_PUBLIC_API_BASE_URL` to the HTTPS API origin. Set the API’s `FRONTEND_ORIGIN` to the matching Vercel origin.
4. After an authorized release, run hosted smoke with `--synthetic-only --require-hosted` against both public URLs. Verify readiness, production inference, private original downloads and cold-start recovery. [Full deployment commands](docs/DEPLOYMENT.md) · [Submission handoff](SUBMISSION_HANDOFF.md)

See the latest build checkpoint for hosted release and notification verification. Browser tests use mobile emulation. Native install and share on physical devices remain unverified. [Build status](BUILD_STATUS.md)

### Known limitations

Unclear or unusual receipts, unsupported payment layouts and ambiguous dates, amounts, or currencies can require review. Statement CSV imports are limited to 50 rows per batch. Groups use one original currency, one workspace owner, and named participants. Separate participant logins, cross-currency settlement, and automated budget or policy features are outside this release. The offline shell requires reconnection for processing and reports. [Build status and remaining gates](BUILD_STATUS.md)

## Credits and AI assistance

**Ashutosh Tanguria · IIT Kharagpur**

Receiptor AI received **extensive assistance from ChatGPT, Claude and OpenAI Codex**. ChatGPT and Codex supported engineering and documentation across the project, including frontend and backend implementation, test creation, debugging, evaluation, and deployment preparation. Claude supplied the original planning blueprint. Gemini, Groq and OpenRouter are separately documented here as application inference providers. [Planning blueprint](reference/Claude-original-blueprint.md) · [Edvinci rules and AI disclosure requirement](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules)

The project uses the third-party libraries listed in the stack above and credits the provider APIs, Frankfurter historical rates, Supabase, and the Telegram Bot API. The original synthetic receipts, screenshots, CSVs and expected values come from the supplied project fixture pack and the release layout challenge. No external receipt corpus is bundled. Inter and Instrument Serif are distributed under the SIL Open Font License. [Source and API references](reference/SOURCES.md) · [Fixture notes](fixtures/README.md) · [Layout challenge generator](scripts/evaluate_document_layouts.py)
