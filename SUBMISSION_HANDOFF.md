# Receiptor AI submission handoff

**Source** [ashutosh-tanguria/Receiptor-AI-EdvinceHack](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack)

**Public app** [Vercel](https://receiptor-ai-xi.vercel.app) and [Render API readiness](https://receiptor-api.onrender.com/ready).

**Engineering revision** [`d0626e1`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/d0626e1) is pushed to `main`. Payment review checkpoint [`96653cc`](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack/commit/96653cc). Both existing hosts served this release. [Build status](BUILD_STATUS.md) · [Hosted smoke](docs/evidence/release/hosted-final-smoke.json).

**Deadline** Sunday, December 13, 2026 at 21:00 IST. Target 19:30 IST. Verify registration and keep links accessible through results. [Official event](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026), [Official PS-02](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/problems/2), [Official rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules).

## Requirement checks

| Official requirement | Local result | Hosted verification |
| --- | --- | --- |
| Batch JPG, PNG, screenshot and PDF upload | Mixed synthetic inputs, partial rejection and persisted processing passed | Passed |
| Merchant, date, amount, currency, visible tax and category | Real Gemini image and PDF extraction and real Groq fallback verified. OpenRouter returned HTTP 429 | Passed with live Gemini |
| Historical conversion into reporting currency | Real Frankfurter v2 USD, EUR and JPY to INR. Decimal and stale-date checks passed | Passed |
| Duplicate, unreadable and inconsistency detection | Exact repeat held out, cropped total stays unknown, mismatch flagged | Passed |
| Confidence and field corrections | Genuine preview highlighting, original download, edit revision and recalculation passed | Passed |
| Spending questions and receipt citations | Local and live Gemini question interpretation, deterministic totals and clickable citations passed | Passed with live Gemini |
| CSV or PDF report | Both formats passed shared snapshot fingerprint and totals checks | Passed |

Verification Studio can include a successful outgoing merchant payment after the user checks its purpose and receipt fields. Matching invoice evidence awaits duplicate review. Signed Telegram capture and the final-outcome outbox have simulated coverage. Live delivery requires a receipt from the existing paired private chat. Render Free can defer background work until the next wake-up. Permanent accounts, collaborative groups and business claims require the existing Supabase Auth project settings. Accounting files passed local structural checks. The demo recording, physical-device QA and submission remain open. [Release evidence](docs/evidence/release/README.md)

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
- [ ] Send one synthetic receipt as a photo to the existing paired Telegram bot. Confirm that one formatted outcome arrives with receipt and workspace buttons.
- [ ] Enable email accounts on Render and Vercel using the existing project’s publishable key. Enable Google only if configured. [Account setup](docs/DEPLOYMENT.md#enable-permanent-accounts-on-the-existing-supabase-project)
- [ ] Record and publish the demo video within three minutes.
- [ ] Submit once through the registered owner account and verify confirmation before the deadline.
