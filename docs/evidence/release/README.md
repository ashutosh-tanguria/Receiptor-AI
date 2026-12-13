# Local release verification

The December 13 Verification Studio release records the final [redacted OCR comparison](verification-studio-ocr.json) and [hosted deployment and regression checks](../../../BUILD_STATUS.md#verification-studio-release). The two supplied PhonePe photos and their field values stayed local.

December 12, 2026 IST. All document and payment fixtures shown here are synthetic. Mobile and tablet dimensions were emulated in Chromium. Telegram tests use simulated Bot API responses.

## Browser evidence

- [Landing](landing.jpg), [Overview](overview.jpg), [Inbox](inbox.jpg), [Verification Studio](verification-studio.jpg)
- [Reconciliation](reconciliation.jpg), [Group balances](group-balances.jpg), [Bill-splitting editor](split-editor.jpg)
- [Assistant](assistant.jpg), [Reports](reports.jpg), [Rendered workspace and group statements](statements.jpg)
- [Mobile Overview](mobile-overview.jpg), [Mobile receipt review](mobile-studio.jpg), [Mobile split](mobile-split.jpg), [Mobile capture and Telegram setup](mobile-capture.jpg)

Seven Chromium journeys passed against the Next.js production build and isolated local OCR API. They exercised a mixed upload and source review, mobile receipt review, tablet navigation, tax correction and filtered export, reconciliation and a partial settlement, the mobile web share target and offline shell, and manual expenses with item-level splitting. The isolated browser database used saved real Frankfurter observations. The [fresh API smoke](fresh-smoke.json) used a separate empty SQLite database and retrieved real EUR and USD historical rates. All seven smoke assertions passed across six uploaded files. The desktop mixed batch passed again after the PDF pagination fix. Two workspace PDF pages and one group PDF page were rendered and inspected.

## Back-end and hosting checks

- 62 backend tests passed. Ruff lint and format verification, frontend lint, type checking and production build exited 0. The production npm dependency audit found zero vulnerabilities.
- A disposable local PostgreSQL instance upgraded schema 3 to 7, applied the migrations twice, preserved a legacy workspace and checked RLS and Data API role grants across 21 tables. The configured hosted database also answered a read-only connection probe. Hosted migrations and deployment await owner authorization.
- The pairing, webhook secret, private-chat enforcement, expiry, replay, revocation, JPG and PDF intake, size limits, reference status, report authorization, polling and restart checks used simulated Telegram traffic. Native installation and share behavior remain unverified on physical devices.

## Extraction measurements

| Run | Exact labeled checks | Routed to review | Inference calls |
| --- | ---: | ---: | ---: |
| Existing 11-file OCR regression | 48/48 | 4 of 11 | 0 |
| Six new synthetic layouts, local OCR | 35/37 | Recorded per file | 0 |
| Three risk cases, live Gemini single pass | 11/11 | 3 of 3 | 3 |
| Same live Gemini primary replies, selective verification | 11/11 | 3 of 3 | 6 |
| Same live Gemini primary replies, always verify | 11/11 | 3 of 3 | 6 |

The three live arms used Gemini `gemini-3.1-flash-lite`, with nine actual API requests across the experiment after sharing the three primary responses. All arms resolved 14 source references and made the same review decisions. Median call times per arm were 3.23 s, 3.13 s and 2.96 s. Additional calls yielded no improvement on these cases. The earlier routine set also found no gain from the five extra calls in always-verify. [Live results](live-three-arm.json) · [Earlier benchmark](../review-statement/README.md)

The layout challenge used six original synthetic layouts including an invoice, cancelled order, two payment confirmations, transaction history and French VAT receipt. OCR missed the standalone amount and currency on one payment confirmation. Status, direction and payee were recovered and the amount could not be linked. The cases were labeled before scoring. The evaluation is a synthetic challenge authored for this release. [Layout output](layout-challenge.json) · [Existing OCR regression](ocr-regression.json)

The provider metadata probe confirmed the configured Gemini, Groq vision and OpenRouter free vision models. One pinned Groq text model was unavailable and the configured Qwen text route remained discoverable. Metadata probes used zero inference calls.

The current API also passed a synthetic end-to-end live check. Two actual Gemini requests extracted the INR 850 receipt and interpreted a spending question. The citation and CSV shared the canonical fingerprint. Receipt storage for this check was local SQLite. [Live API smoke](live-api-smoke.json)
