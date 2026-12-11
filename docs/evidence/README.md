# Local verification evidence

Screenshots are from the real Next.js production build with synthetic documents. The API ran locally with SQLite and Tesseract. Historical FX requests used Frankfurter v2. No hosted models or account-backed services were used in these screenshots.

| View | Desktop | Mobile or tablet |
| --- | --- | --- |
| Landing | [1440×900](desktop-landing.png) | [390×844 viewport](mobile-landing.png) |
| Overview | [1440×900](desktop-overview.png) | [390×844 viewport](mobile-overview.png) · [820×1180 viewport, dark](tablet-dark-overview.png) |
| Receipt inbox | [1440×900](desktop-inbox.png) | |
| Verification Studio | [1440×900 viewport](desktop-studio.png) | [390×844 viewport](mobile-studio.png) |
| Proof drawer | [1440×900](desktop-proof.png) | |

- [Historical FX feasibility](live-historical-fx.json) records live fixture-date results and the identity case.
- [Fresh-input smoke](local-smoke.json) exercised all six judge-style actions locally across six synthetic uploads.
- [OCR regression](ocr-regression.json) covers 11 supplied development fixtures, including multilanguage, ambiguous, cropped and scanned inputs.
- Backend regression covers real local OCR and test doubles for provider failures, fallback, rate limits and selective verification. Browser tests use Chromium with the real frontend and API.
- Account-backed AI, the paired live benchmark, Supabase, and a public cold start still require credentials and deployment.
