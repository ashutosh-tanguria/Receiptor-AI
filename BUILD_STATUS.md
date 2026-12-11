# Receiptor AI build status

Checkpoint 2026-12-12 02:36 IST. The Dec 13 deadline is 21:00 IST and the owner target is 19:30 IST. [Official rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules)

Engineering revision `fab265d5ca569337b8bb46c751fbed6cf2eb281f` was pushed to the authorized public [GitHub main branch](https://github.com/ashutosh-tanguria/edvince-hackathon).

| Gate | State | Evidence |
| --- | --- | --- |
| G0 feasibility | OCR, PDFium and real FX checked. Live AI open. | Tesseract 5.5.0 with eng/fra/hin/jpn. Real Frankfurter v2 accepted current fixture pairs and a Saturday request. No provider credential or quota access. |
| G1 vertical slice | Local verified. Hosted gate open. | Fresh original uploads, persistent SQLite jobs, scoped previews, display and CSV verified. PostgreSQL and Supabase await credentials. |
| G2 money and review | Local verified | Decimal rules, printed-claim mismatch, tax components, historical-rate constraints, exact duplicates, manually confirmed values, revisions and canonical totals exercised. FX retries persist and stop after three automatic attempts per key. |
| G3 agent and assistant | Local and test-double checks passed. Live provider gate open. | Conditional LangGraph with JSON-serializable state, real OCR sourcing, one targeted call, bounded fallback, typed query scopes and cited totals. Test-double records are confined to tests. |
| G4 UI and public P0 | Local production UI verified. Public gate blocked. | Desktop 1440×900, mobile 390×844 and tablet 820×1180 Chromium journeys and screenshot inspection. Owner hosting access is required. |
| G5 evaluation and Chaos Pack | Local regression complete. Live benchmark open. | 11 synthetic development fixtures, 48/48 labeled field checks, four reviews. Paired single/selective runner requires confirmed free provider access. |
| G6 payments | Deferred by live gate | Identified payment and refund-direction exceptions are held outside spending. Reconciliation and imports are outside this local release. |
| G7 release | Source and handoff ready. Public smoke and submission pending. | Locked dependencies, migration and hosting configuration, local setup, smoke, documentation and storyboard. |

## Recorded checks

- `scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q` — exit 0, 18 passed. Uses genuine Tesseract/PDFium, SQLite transactions and explicitly mocked provider replies and failures.
- Backend Ruff check and format check — exit 0. Next.js ESLint, type check and production build — exit 0. npm production dependency audit — zero reported vulnerabilities at execution.
- `npm --prefix apps/web run test:e2e` with available Chromium headless shell 1255 — three local browser flows. Walkthrough includes partial batch acceptance, preview evidence, manual correction, proof, assistant citation, export, refresh, mobile keyboard interaction and dark appearance.
- `scripts/smoke.py --synthetic-only --cleanup` — six local checks passed on six uploads, including a freshly generated JPG and live Frankfurter USD/EUR rates. A transient FX timeout on an earlier run was addressed by persisted retries and waiting for pending rates during smoke.
- `scripts/evaluate.py --mode ocr --synthetic-only` — exit 0. Synthetic development regression, no hosted inference. Exact case-level output and viewport screenshots are under [docs/evidence](docs/evidence/README.md).
- Fixture hashes match the supplied package. Staged files were scanned for key-like patterns before pushes. No test key or private receipt is committed.

## Remaining owner actions

Provision one free-eligible provider, private Supabase storage and the Render/Vercel services. Run the [hosted verification](docs/DEPLOYMENT.md), then fill the public links, record the demo and submit through the registered owner account. Docker and hosted persistence remain unverified in the workspace. [Owner setup](OWNER_SETUP.md), [Submission handoff](SUBMISSION_HANDOFF.md).
