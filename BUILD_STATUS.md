# Receiptor AI build status

Checkpoint 2026-12-12T02:18:44+05:30 IST. Official deadline Dec 13 at 21:00 IST, owner target 19:30 IST.

| Gate | State | Evidence |
| --- | --- | --- |
| G0 feasibility | Local OCR, PDF and live FX checked. AI gate open. | Tesseract 5.5.0 with eng/fra/hin/jpn. Real Frankfurter requests reached USD, EUR and JPY to INR on fixture dates. Provider credentials absent. |
| G1 vertical slice | Implemented locally | Next.js workspace and FastAPI intake, private originals, durable jobs, receipt inspection and CSV. Four backend tests passed on Python 3.12.14, including real OCR on JPG/PNG, scanned PDF and native PDF. Desktop/mobile browser gate in progress. |
| G2 money and review | Implemented locally, expanded regression pending | Decimal validation, historical FX cache, review edits, duplicate decisions, canonical proof/CSV tested in local flow. |
| G3 agent and assistant | Implemented locally, live integration pending | Conditional LangGraph, source matching, bounded adapters, typed read-only assistant. Provider failure and routing test coverage being expanded. |
| G4 public P0 | Blocked | Hosted AI, Supabase and deployment account credentials required. |
| G5 evaluation | In progress | OCR regression ran against seven fixture documents. Live model benchmarking requires owner credentials. |
| G6 payments | Deferred | Entry after live P0 per numbered specs. |
| G7 release | In progress | Owner setup recorded. Deployment configuration, hosted smoke and release handoff pending. |

- Local tests: four backend checks and frontend typecheck passed. Commands are listed in the README.
- Live FX: HTTP 200 for USD→INR 2026-11-28 (92.69), EUR→INR 2026-11-30 (101.18) and JPY→INR 2026-11-30 (0.5801), with provider records. These are reference rates.
- Git base revision: a1b1081, pushed to authorized GitHub main. Current implementation follows in the next milestone commit.
- No model ID selected for live use. Public OpenRouter catalog had explicitly free vision routes, with account inference untested. No public app URL.
- Next: exercise provider routing and browser journeys, inspect responsive screenshots, prepare production deployment and submission handoff.
