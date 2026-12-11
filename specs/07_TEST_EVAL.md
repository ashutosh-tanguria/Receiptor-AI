# 07 — Test and evaluation contract

## Official judge flow matrix (all mandatory, on public app)
| ID | Test | Pass |
|---|---|---|
| J1 | Fresh batch with clean Indian, foreign-language/currency, screenshot and PDF | extracts structured fields, shows evidence/confidence, valid historical FX, no invented values |
| J2 | Crop/blur | missing/unreadable field flagged, readable fields preserved; not fabricated |
| J3 | Same file twice | warning visible, no silent double count or deletion, user can resolve |
| J4 | Edit amount/date/currency/category | revisions, validation, FX, proof, ledger and export update consistently |
| J5 | Ask travel/food spending and follow sources | exact canonical amount, correct period/currency, authorized clickable source IDs; unsupported question not guessed |
| J6 | Download report | actual per-row sums match canonical verified/provisional subtotals, visible excluded/unknown rows, correct fingerprint snapshot |

## Deterministic unit tests
- Decimal rounding JPY 0, INR/USD/EUR 2, KWD 3; 0.1/0.2 exact; negative refund; currency exponent unknown; decimal comma parsing; malformed/nonfinite/oversized input.
- Tax inclusive/exclusive GST, separate components, discount applied once, tip, fee, subtotal missing, line mismatch, printed total vs paid vs balance, unknown breakdown UNAVAILABLE; don't mutate printed amount. Quantity × unit price test. Ambiguous date/currency null/review, no invented tax.
- FX identity, real historical fixture mocked for offline arithmetic, weekend observation earlier, future observed rejected, >7 days stale pending, invalid pair/rate, provider timeout, cache and explicit refresh; actual live call separately recorded.
- Evidence label/amount context (subtotal mistaken for total), repeated number wrong region, fabricated quote, OCR disagreement, null, user confirmation conflict; bounded selective route, no second-pass-only verified.
- Exact duplicate and legitimate twin, multiple copies, keep/exclude/restore, edit rechecks; same hash distinct workspace isolated. Proof stable same snapshot, changed revision/FX changes fingerprint. CSV text injection escaped, negatives numeric preserved.
- Assistant planner Pydantic rejects invalid tool names/args, wrong workspace IDs, unsupported query; deterministic results not reassigned to wrong category/period, citations subset of source IDs.
- Payment extension if shipped: successful vs pending/failed/incoming; refund/transfer; history rows do not borrow neighbor amount; restaurant receipt + screenshot + CSV match -> one expense ₹850 after explicit link; ambiguity review; keep separate/unlink restores original count; different currency/partial payment never auto-linked; unresolved matches not double-counted.

## Integration and resilience
Mock providers only in explicit test mode; CI no real keys. Test partial batch failure, invalid schema, 429/timeout then bounded retry/fallback, no provider available -> retryable, FX outage -> pending, missing secrets -> clear configuration error. Persistent job claim/recovery, stale worker can't commit after lease, restart and refresh, edit race 409, authorization across receipts/jobs/proofs/previews/export/patch/delete, workspace deletion revokes access, private object access expires, malicious receipt text cannot execute tools, oversized file rejected. Use transaction tests where actual DB available; label mocks and real separately. Test budget counters atomically. Live smoke from fresh anonymous browser + actual unfamiliar fixture, after cold start, on deployed URL. Test mobile and desktop; minimal Playwright script where feasible. Save actual command results.

## Reproducible evaluation
Use `fixtures/ground_truth.json`, synthetic original data plus optionally CORD/SROIE after license checks. Do not redistribute unknown-license data. Split by original receipt family; transformed duplicates/crops stay in same split, avoid leakage. Tune only dev, freeze prompts/thresholds before held-out. Small sample size caveat. Ground truth describes printed claims, not what should be inferred. Blurry case may retain some readable fields, so measure abstention and evidence manually as appropriate. For multilingual test report actual language coverage. Keep labeled IDs, model/version, provider, prompt version, date, latency, calls, tokens if reported, raw predictions sanitized, exact-match normalization rules and errors.
- A single-pass: same model, same files, no second pass.
- C selective: same initial outputs where practical, deterministic evidence checks and one targeted call when flagged.
- B always-verify: same verification budget/prompt for every eligible receipt; optional if quota insufficient. Do not compare measured C to imaginary measured B. Report estimated counterfactual separately. Ensure common test set and report differences in fallback.
Metrics: per-field merchant/date/currency/total/tax exact match, abstention coverage, errors caught and false reviews, confidence bucket accuracy (not calibrated), duplicate precision/recall, evidence correctness manually reviewed, conversion correctness, Q&A exact correctness/citations, calls/receipt, latency median/p95 if sample size adequate (else individual results), export reconciliation. Count wrong non-null and unknown separately; don't inflate accuracy by skipping unresolved. Report denominators and all failures, confidence limitations, small sample. Save `eval/results/*.json` and README table. No invented results. Suggested target deterministic fixtures 100% pass, all official judge flows pass; model performance measured, not promised.

## Gate output
`BUILD_STATUS.md` records actual test commands, exits, date, commit, mock/live distinction, results, defects and next actions. Write live smoke script taking URL and explicit sample-only opt-in; never upload real personal data. Fail exit code if any mandatory case fails. If credentials blocked, mark not run. Release owner checks live URLs and source access independently.
