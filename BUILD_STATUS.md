# Receiptor AI build status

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
