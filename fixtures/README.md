# Original synthetic test fixtures

All inputs are fictional, visibly marked synthetic (CSV reference IDs use SYN-), not real payments or evidence of actual purchases. Created for this project; no external receipt data or font binaries bundled. You may use these fixtures in your hackathon repo and demo. The accompanying `ground_truth.json` contains expected printed claims and behavior, **not measured model output**. `generate_fixtures.py` reproduces them with Pillow/reportlab and system fonts (set paths if needed). Images include Japanese and French PDF; OCR language support must be tested. Do not expose actual financial documents.

## First batch (G0)
- `samples/clean_gst.png` (INR), `samples/usd_subscription.png` (USD Saturday), `samples/hotel_fr.pdf` (EUR, French, one two-page invoice), `samples/receipt_jp.png` (JPY, Japanese), `samples/scan_pdf.pdf` (image-only PDF), `samples/cropped_total.png`, `samples/blurry.png`, `samples/duplicate_exact.png`.
- Gate uses selected held-out examples only for capability checks; if viewed/tuned, treat them as dev and generate fresh held-out families before reporting evaluation. Do not reuse tuned inputs as independent holdout.

## Chaos Pack
Choose a small batch (max 10 per upload): clean GST, foreign invoice, USD, mismatch, crop, exact duplicate, ambiguous date/currency, prompt injection text, refund, optional Japanese. Keep resized copy and legitimate twin for separate duplicate tests. A full pack includes >10 files; split uploads into batches. Expected outcomes from JSON. No assumed FX amounts; live fetch actual rate and test deterministic arithmetic.

## Payment matching fixture (optional feature)
In an isolated workspace upload only `clean_gst.png`, `payment_success.png`, and `transactions.csv`. On confirming matching source links for the successful debit, canonical expense should be INR 850, not 2,550; failed/pending/incoming rows excluded. `payment_history.png` contains same four fictional transactions, so importing it too should not double-count. Add `legitimate_twin.png` for ambiguity regression: same date/amount and different invoice; must not auto-merge. Use user-confirmed matching; exact copies and possible matches remain auditable.

## Validation notes
JSON splits are illustrative family groupings; first-hour gate can expose some holdout families, so create a truly untouched held-out set after gate. Category labels are examples; map to taxonomy. Blur case intentionally qualitative. Report actual results, not fixture expectations. All generated data is synthetic; no third-party data license assumptions.
