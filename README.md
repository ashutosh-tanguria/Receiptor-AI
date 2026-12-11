# Receiptor AI — Codex build pack

**Edvinci AI Hackathon 2026 · PS-02 / AI for work · solo**

This is an execution specification and synthetic fixture pack, not an implemented application. Start a new repository during the hackathon. The official window is Dec 11, 2026 21:00 IST to Dec 13, 2026 21:00 IST; target submitting by **Dec 13 19:30 IST**. Recompute available time on startup. No promise of completion or wins; actual API access and deployment must be demonstrated.

## Start here (owner)
1. Extract this folder under `~/Projects/Receiptor-AI` (or any new empty project directory). Open the extracted root itself in Codex CLI or VS Code. `AGENTS.md` must be visible at the workspace root.
2. Set up Google AI Studio, Supabase, GitHub, Vercel and Render accounts; Groq is optional. See `specs/02_STACK_SETUP.md`. Copy `.env.example` to `.env.local` or follow the application's generated env instructions. Do not put keys into the chat, public repo or frontend. Avoid paid services. If credentials are not ready, Codex can do local deterministic work but cannot certify live integration.
3. Paste **the entire `prompts/START_CODEX.md`** into a fresh Codex session, with the folder open. It directs Codex to implement the product, not merely return another plan.
4. Review `BUILD_STATUS.md` between phases. If the session closes, reopen the same folder and paste `prompts/RESUME_CODEX.md`.
5. Owner performs external account sign-ins, secret provisioning, public repo/deploy authorization, recording and actual submission. Codex should prepare commands and continue unblocked work rather than invent completion. Do not provide secrets in the prompt.

## Reading order (agent)
`AGENTS.md` → `specs/00_PRODUCT.md` → `specs/01_BUILD_PLAN.md` → `specs/02_STACK_SETUP.md` → `specs/03_PIPELINE.md` → `specs/04_LEDGER_PAYMENTS.md` → `specs/05_API_DATA_SECURITY.md` → `specs/06_UI_UX.md` → `specs/07_TEST_EVAL.md` → `specs/08_RELEASE.md`. Read `fixtures/README.md` and `fixtures/ground_truth.json` before tests. Use `templates/` for handoff and public README. The Claude report in `reference/` is historical context only; the final specs override it. `reference/SOURCES.md` records primary documentation and unverified items.

## Locked goal
Build a real, publicly accessible receipt-to-expense-report web application. Signature capabilities: source-backed field confidence, bounded selective verification, honest totals, proof chips, grounded spending assistant and optional payment screenshot/history reconciliation. No bank login or live financial account linking. All financial arithmetic deterministic; no guessed financial numbers. Prefer a small reliable product over a large incomplete one.

## What is included
- Agent rules, execution/resume prompts, phased gates and explicit feature cut order.
- Product, model, financial, payment reconciliation, data/API, UI and security specs.
- Reproducible acceptance criteria, evaluation design, deployment and demo checklist.
- Original synthetic JPG/PNG/PDF/CSV fixtures and labeled expectations (not measured extraction results), including multilingual, payment history, duplicate, tax and unreadable cases.
- Source links, Claude reference, environment template and build-state template.

## Not included
No production application, real credentials, verified live API results, deployed services or fabricated benchmarks. The agent must implement and test those. The synthetic fixtures are planning/test assets, not real bills and never proof of payment. Do not represent seeded data as live processing.
