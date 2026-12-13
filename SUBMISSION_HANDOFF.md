# Receiptor AI submission handoff

**Source** [ashutosh-tanguria/Receiptor-AI-EdvinceHack](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack)

**Public app** [Vercel](https://receiptor-ai-xi.vercel.app) and [Render API readiness](https://receiptor-api.onrender.com/ready).

**Engineering revisions** The Render API serves [`02ecaf6`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/02ecaf6). The Vercel app includes frontend follow-up [`6a198d4`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/6a198d4). [Build status](BUILD_STATUS.md) · [OCR comparison](docs/evidence/release/verification-studio-ocr.json) · [Hosted browser checks](docs/evidence/release/verification-studio-hosted-browser.json).

**Deadline** Sunday, December 13, 2026 at 21:00 IST. Target 19:30 IST. Verify registration and keep links accessible through results. [Official event](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026), [Official PS-02](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/problems/2), [Official rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules).

## Requirement checks

The latest six-file hosted smoke passed all seven workflow checks. It made one successful Gemini Flash Lite fallback call and used real USD and EUR historical rates. The table also includes prior acceptance checks for model-assisted questions and alternate providers. [Latest hosted smoke](docs/evidence/release/verification-studio-hosted-smoke.json) · [Build status](BUILD_STATUS.md)

| Official requirement | Local result | Hosted verification |
| --- | --- | --- |
| Batch JPG, PNG, screenshot and PDF upload | Mixed synthetic inputs, partial rejection and persisted processing passed | Passed |
| Merchant, date, amount, currency, visible tax and category | Real Gemini image and PDF extraction and real Groq fallback verified. OpenRouter returned HTTP 429 | Passed with live Gemini |
| Historical conversion into reporting currency | Real Frankfurter v2 USD, EUR and JPY to INR. Decimal and stale-date checks passed | Passed |
| Duplicate, unreadable and inconsistency detection | Exact repeat held out, cropped total stays unknown, mismatch flagged | Passed |
| Confidence and field corrections | Genuine preview highlighting, original download, edit revision and recalculation passed | Passed |
| Spending questions and receipt citations | Local and live Gemini question interpretation, deterministic totals and clickable citations passed | Passed with live Gemini |
| CSV or PDF report | Both formats passed shared snapshot fingerprint and totals checks | Passed |

Verification Studio lists All, Needs Review, Verified and Excluded with counts. Select a document, inspect its source, choose a proposed value or enter a correction, then select **Save & Complete Verification**. Use **Review Again** to edit a verified record and **Reprocess Document** to reread its stored original. Confirmed fields and prior audits are retained. Contradictory payment direction or status is rejected. The two private PhonePe screenshots matched 20/20 checks before and after. Thirteen synthetic layouts improved from 63/91 to 91/91, including synthetic Paytm, Google Pay, BHIM, a degraded receipt and a scanned GST invoice. The handwriting-style layout used transformed type. [Redacted comparison](docs/evidence/release/verification-studio-ocr.json)

Signed Telegram capture and the outcome outbox have simulated end-to-end coverage. Production recorded a Bot API acknowledgement for review on the active binding, plus an earlier financial delivery. Fresh held-to-verified delivery requires an authorized test workspace paired to the intended chat. Claiming an existing guest workspace preserves its pairing. Render Free may defer background delivery until it wakes. The demo recording, physical-device QA and submission remain open. [Build status](BUILD_STATUS.md) · [Release evidence](docs/evidence/release/README.md)

## Short description

Receiptor AI helps freelancers and treasurers verify expenses, reconcile payments and split bills. It reads images and PDFs, links extracted fields to their source and routes uncertain claims for review. Historical currency conversion, payment coverage and group balances use deterministic calculations. Users can follow the assistant’s receipts and export workspace or group statements.

## Three-minute demo

| Time | Show |
| --- | --- |
| 0:00–0:20 | Open the public app and explain the expense-reporting problem. |
| 0:20–0:45 | Upload a clean receipt, foreign PDF, cropped file and exact repeat to a fresh workspace. Cut loading time honestly if needed. |
| 0:45–1:25 | Open Verification Studio. Highlight a printed amount, review the crop, and correct or confirm a field. |
| 1:25–1:45 | Open a proof. Compare the original claim, historical FX and verified total. |
| 1:45–2:10 | In a prepared synthetic workspace, link the INR 850 debit to the INR 850 invoice. Show the single expense contribution. |
| 2:10–2:30 | Open a shared expense and show two payers, participant balances and a partial settlement. |
| 2:30–2:45 | Ask a spending question, open the cited receipt and show the exported fingerprint. |
| 2:45–3:00 | Summarize the measured regression results and the actual live model used. |

Use the synthetic originals, hide account/credential screens and show only live checks actually run.

For a local rehearsal, open [the local app](http://localhost:3000), choose **Try the Chaos Pack**, and use the three examples on Overview. Open the missing total, inspect FX on the hotel invoice, then follow the exact-repeat exclusion to the original. The rehearsal uses OCR and rules. Use a fresh standard workspace and the live provider route for the final recording after the hosted smoke passes.

## Owner checklist

- [x] Verify a free provider with live synthetic inputs and record the model.
- [x] Provision and verify the private Supabase Storage bucket.
- [x] Verify that the configured PostgreSQL URI opens a read-only connection.
- [x] Deploy the update to the existing Render and Vercel services.
- [x] Run the six-file hosted smoke with `--require-hosted`. The production URLs, original download authorization and export consistency passed.
- [ ] Verify the public project and demo links in a fresh browser profile before submission.
- [x] Record the paired model evaluation on the synthetic development fixtures.
- [ ] Pair the intended workspace in Capture. Send the synthetic payment screenshot as a photo, confirm one review message, and classify it as a merchant expense in Verification Studio. Confirm one verified message with receipt and workspace buttons. [Synthetic screenshot](fixtures/payment_screenshot_synthetic.jpg)
- [ ] Confirm sign-in with the existing permanent account and verify the intended workspace is connected in Capture. [Account setup](docs/DEPLOYMENT.md#enable-permanent-accounts-on-the-existing-supabase-project)
- [ ] Record and publish the demo video within three minutes.
- [ ] Submit once through the registered owner account and verify confirmation before the deadline.
