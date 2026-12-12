# Local verification evidence

[GST, Verification Studio and financial analytics update](tax-analytics/README.md) includes the independent QA samples, fresh local smoke and current screenshots.

Screenshots are from a local Next.js production build with synthetic documents, Tesseract and the Frankfurter v2 historical FX endpoint. The updated browser run used local PostgreSQL 18.7. The fixture files match the supplied hashes.

| View | Desktop | Mobile or tablet |
| --- | --- | --- |
| Landing | [1440×900](desktop-landing.png) | [390×844 viewport](mobile-landing.png) |
| Overview | [1440×900](desktop-overview.png) | [390×844 viewport](mobile-overview.png) · [820×1180 viewport, dark](tablet-dark-overview.png) |
| Receipt inbox | [1440×900](desktop-inbox.png) | |
| Verification Studio | [1440×900 viewport](desktop-studio.png) | [390×844 viewport](mobile-studio.png) |
| Proof drawer | [1440×900](desktop-proof.png) | |

- [Historical FX feasibility](live-historical-fx.json) records live fixture-date results and the identity case.
- [Fresh-input smoke](local-smoke.json) passed all six judge-style actions on local PostgreSQL with six synthetic uploads. A second workspace was denied access to restricted sources and reports. The authorized original matched the upload byte for byte.
- [OCR regression](ocr-regression.json) covers 11 synthetic development fixtures, including multilingual, ambiguous, cropped and scanned inputs. All 53 returned evidence references resolved to a source line. That measures referential integrity, while the backend and browser tests exercise context and highlight alignment on specific fixtures.
- PostgreSQL migrations 1–3 applied successfully. All 12 app tables had row-level security and none granted `SELECT` to the test `anon`, `authenticated` or `service_role` roles. A separate API and PostgreSQL restart preserved a synthetic receipt, guest access, preview, original bytes, verified INR 850.00 and snapshot fingerprint.
- Backend tests use test doubles for provider replies and Storage failures. Separately, the real Supabase private bucket passed authenticated upload/download, anonymous denial and synthetic-object cleanup. The full app used a fresh generated JPG, Gemini extraction and a Gemini-interpreted assistant question, live Frankfurter FX, an authenticated original and a matching CSV fingerprint with a temporary SQLite job database. Hosted PostgreSQL and cold-start checks remain open.

## Live AI results from December 12, 2026

| Run | Outcome |
| --- | --- |
| [Gemini first four](live-gemini-feasibility.json) | Four live model extractions. 22/23 labeled fields exact, no rereads needed. |
| [Gemini seven additional fixtures](live-gemini-challenges.json) | Seven live model extractions. Both arms matched 24/25 labeled fields. Selective added five rereads and did not improve the labeled answers on this subset. |
| [Gemini mismatch rerun](live-gemini-mismatch-regression.json) | Fixed a warning the main run had missed. Both arms kept the printed INR 580.00, flagged the arithmetic mismatch and routed it to review. |
| [Groq fallback](live-provider-fallback.json) | An unavailable primary catalog entry triggered one successful real Groq call. Six labeled fields matched. |
| [OpenRouter probe](live-openrouter-probe.json) | HTTP 429. OCR produced fixture values and the live-only check failed as expected. |

The two Gemini benchmark batches use shared primary replies per document. Single-pass used 11 calls, 14,754 input tokens and 6,146 output tokens. Selective used 16 calls, 20,486 input tokens and 6,558 output tokens. These are synthetic development measurements, including fixtures previously used during development.

```sh
AI_FALLBACK_PROVIDERS=gemini scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py \
  --mode paired --synthetic-only --limit 4
AI_FALLBACK_PROVIDERS=gemini scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py \
  --mode paired --synthetic-only --start 5 --limit 7
```
