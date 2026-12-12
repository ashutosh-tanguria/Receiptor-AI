# Receiptor AI build status

Checkpoint 2026-12-12 10:40 IST. The December 13 submission cutoff is 21:00 IST with an owner target of 19:30 IST. [Official rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules)

Engineering revision [`1374795`](https://github.com/ashutosh-tanguria/edvince-hackathon/commit/1374795). [Authorized source](https://github.com/ashutosh-tanguria/edvince-hackathon)

| Gate | State | Evidence |
| --- | --- | --- |
| G0 feasibility | Local OCR, PDF and FX verified. Account-backed AI pending. | OpenRouter catalog confirmed image and JSON metadata for `google/gemma-4-26b-a4b-it:free` without inference. Configured model discovery returned zero routes. |
| G1 vertical slice | Local SQLite and PostgreSQL verified. | Fresh mixed uploads, original and preview access, durable jobs, and scoped CSV. PostgreSQL 18.7 and the API restarted with the synthetic receipt and its exact snapshot intact. |
| G2 money and review | Local verified. | Decimal validation, real historical FX, duplicate exclusions, and amount correction and recalculation tested. CSV includes reporting scope, validation, FX provenance and related duplicate IDs. |
| G3 agent and assistant | Local and provider test-double paths verified. | Gemini, Groq and OpenRouter catalog checks, bounded fallback, 429 cooldown, usage records, one targeted reread, typed queries and cited ledger answers. |
| G4 public P0 | Local production frontend verified. Hosted gate pending. | Desktop, tablet and mobile Chromium passed. Supabase HTTP contract tested with a double. No account-backed storage or public URLs were available. |
| G5 evaluation and Chaos Pack | Local regression and guided rehearsal verified. | 11 synthetic fixtures, 48/48 labeled field checks, 53 resolved source references, four files routed to review. The paired live evaluation requires an eligible project key. |
| G6 payment extensions | Deferred until public P0 passes. | Payment and history records identified by the receipt pipeline are held outside spending. Multi-transaction imports and reconciliation remain open. |
| G7 release | Source updated. Public verification and owner submission pending. | Deployment commands, smoke script, demo storyboard and required owner actions are in the handoff. |

## Checks recorded at this checkpoint

- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` exited 0 with 22 passed. Ruff format and lint, Next.js lint and typecheck, and production build exited 0. The production npm audit reported zero vulnerabilities.
- `npm --prefix apps/web run test:e2e` exited 0 with three passed using local Chromium headless shell 1255 via `RECEIPTOR_CHROMIUM_EXECUTABLE`. The first default launch returned exit 1 because this Playwright install expected Chromium 1259. The successful run covered 1440×900, 820×1180 and 390×844 and includes original download, evidence review, the Chaos Pack guide, citations, export and refresh.
- `scripts/smoke.py --synthetic-only --cleanup` exited 0 on PostgreSQL with six judge-style checks, six files, real USD and EUR historical FX, another-workspace access rejection, exact original bytes, corrected totals and CSV reconciliation. A separate stop/start check verified the original, preview, guest token, total and fingerprint after restarting PostgreSQL and the API.
- The smoke also exited 0 against the running local SQLite preview with `--web http://localhost:3000`, including frontend access and CORS.
- PostgreSQL applied schema migrations 1–3. Twelve app tables had row-level security and none gave `SELECT` to the three test Data API roles. Backend tests exercised upload, fetch and deletion using a Supabase HTTP double and tested rejection of a public bucket.
- `scripts/evaluate.py --mode ocr --synthetic-only` exited 0. `scripts/evaluate.py --mode discover` returned exit 1 with zero configured routes and zero inference calls. The source fixture hashes passed. [Evidence](docs/evidence/README.md)

## Local rehearsal and remaining release gate

The production build serves a loopback [local demo](http://localhost:3000). Open **Try the Chaos Pack** and follow the source review cards. The API runs in local OCR mode with a separate SQLite preview database. Commands to reproduce the app are in the README.

The owner is provisioning one eligible free provider, private Supabase storage and Render/Vercel access. Once configured, run the four-sample live feasibility test, then the hosted smoke with `--require-hosted`, verify the actual deployment URLs, and record the deployed revision. Docker build/run, account-backed AI, actual Supabase Storage, public cold start and final submission remain open. [Owner setup](OWNER_SETUP.md), [Deployment guide](docs/DEPLOYMENT.md), [Submission handoff](SUBMISSION_HANDOFF.md)
