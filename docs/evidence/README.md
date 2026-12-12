# Local verification evidence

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
- Backend tests use test doubles for provider replies and the Supabase Storage HTTP contract. The account-backed benchmark, real Supabase Storage and hosted cold start still need owner provisioning.
