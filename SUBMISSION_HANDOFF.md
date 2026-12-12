# Receiptor AI submission handoff

**Source** [ashutosh-tanguria/edvince-hackathon](https://github.com/ashutosh-tanguria/edvince-hackathon)

**Public app** Awaiting owner deployment and live smoke. Use [the deployment guide](docs/DEPLOYMENT.md) when the service accounts are ready.

**Engineering revision** See the [current checkpoint](BUILD_STATUS.md). After deploying, record the exact service revisions and verified public URLs in the owner’s submission.

**Deadline** Sunday, December 13, 2026 at 21:00 IST. Target 19:30 IST. Verify registration and keep links accessible through results. [Official event](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026), [Official PS-02](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/problems/2), [Official rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules).

## Requirement checks

| Official requirement | Local result | Hosted verification |
| --- | --- | --- |
| Batch JPG, PNG, screenshot and PDF upload | Mixed synthetic inputs, partial rejection and persisted processing passed | Pending |
| Merchant, date, amount, currency, visible tax and category | Real Gemini image and PDF extraction and real Groq fallback verified. OpenRouter returned HTTP 429 | Pending public verification |
| Historical conversion into reporting currency | Real Frankfurter v2 USD, EUR and JPY to INR. Decimal and stale-date checks passed | Pending |
| Duplicate, unreadable and inconsistency detection | Exact repeat held out, cropped total stays unknown, mismatch flagged | Pending |
| Confidence and field corrections | Genuine preview highlighting, original download, edit revision and recalculation passed | Pending |
| Spending questions and receipt citations | Local and live Gemini question interpretation, deterministic totals and clickable citations passed | Pending public verification |
| CSV or PDF report | Both formats passed shared snapshot fingerprint and totals checks | Pending |

Implemented extras include conditional LangGraph verification, source evidence review, Proof Chips, a Trust Meter, receipt history, the guided synthetic Chaos Pack, interactive spending breakdowns, and light/dark appearance. The current local checks include 47 backend tests, four Chromium journeys, and a six-file judge-style smoke with PDF/CSV parity. The PDF includes source references, historical FX observations, refunds, tax and review items. Live Gemini matched 46/48 labeled fields on 11 synthetic documents. The selective arm added five targeted rereads. Live Groq fallback, one Gemini-interpreted assistant question, and the private Storage round trip passed. Hosted PostgreSQL, public cold start and the deployed judge workflows remain open. The local review build is running at [localhost](http://localhost:3000). [Current screenshots and report evidence](docs/evidence/review-statement/README.md) Payment reconciliation follows the live core gate. [Recorded evidence](docs/evidence/README.md)

## Short description

Receiptor AI helps freelancers and treasurers convert receipt batches into an expense ledger they can trace. It reads images and PDFs, links extracted fields to the source and routes uncertain claims for review. Historical currency conversion and totals run in deterministic code. Users can correct fields, ask spending questions linked to receipts, and export both formats from the same snapshot.

## Three-minute demo

| Time | Show |
| --- | --- |
| 0:00–0:20 | Open the public app and explain the expense-reporting problem. |
| 0:20–0:45 | Upload a clean receipt, foreign PDF, cropped file and exact repeat to a fresh workspace. Cut loading time honestly if needed. |
| 0:45–1:25 | Open Verification Studio. Highlight a printed amount, review the crop, and correct or confirm a field. |
| 1:25–1:55 | Open a proof. Compare the original claim, historical FX date, verified total and held rows. |
| 1:55–2:25 | Ask about food or travel spending, then open a cited receipt. |
| 2:25–2:45 | Download CSV and show the matching snapshot fingerprint. |
| 2:45–3:00 | Summarize the measured regression results and the actual live model used. |

Use the synthetic originals, hide account/credential screens and show only live checks actually run.

For a local rehearsal, open [the local app](http://localhost:3000), choose **Try the Chaos Pack**, and use the three examples on Overview. Open the missing total, inspect FX on the hotel invoice, then follow the exact-repeat exclusion to the original. The rehearsal uses OCR and rules. Use a fresh standard workspace and the live provider route for the final recording after the hosted smoke passes.

## Owner checklist

- [x] Verify a free provider with live synthetic inputs and record the model.
- [x] Provision and verify the private Supabase Storage bucket.
- [ ] Complete the PostgreSQL Session pooler URI, apply migrations, and deploy the API and frontend using the free-eligible accounts.
- [ ] Run the hosted smoke with `--require-hosted`; verify the deployed URLs, free-host cold start and source access in incognito.
- [x] Record the paired model evaluation on the synthetic development fixtures.
- [ ] Update the final gate status and link the deployed revision.
- [ ] Record and publish the demo video within three minutes.
- [ ] Submit once through the registered owner account and verify confirmation before the deadline.
