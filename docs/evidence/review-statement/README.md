# Receipt review and statement verification

December 12, 2026 IST. This checkpoint uses local production builds and supplied synthetic receipts. [Build status](../../../BUILD_STATUS.md)

## OCR and live model evaluation

The compressed French bistro preview initially yielded `TVA incluse 1995`. A grayscale, autocontrasted crop read `TVA incluse 1,95` with French OCR. A second crop enlarged 2× gave the same reading with French and English OCR. The application keeps the original OCR reading, maps the successful crop back to the genuine page region, and admits EUR 1.95 in known tax. The printed total is EUR 21.50. This repro made zero model calls. [French repro](french-vat.json)

| Live Gemini `gemini-3.1-flash-lite` sample | Single pass | Selective | Always verify |
| --- | --- | --- | --- |
| Five routine fixtures | 28/29 exact, 5 calls | 28/29 exact, 5 calls | 28/29 exact, 10 calls |
| Inconsistent printed total | 5/5 exact, 2 attempts | 5/5 exact, 3 attempts | 5/5 exact, 3 attempts |

The three strategies used the same primary reply for each fixture. Always verifying added five calls on the routine set with no accuracy gain. One inferred category remained wrong in all arms. Every arm flagged the inconsistent receipt and preserved its printed amount. The one-fixture mismatch run wrote the complete result before the wrapper's 55-second timeout returned 124. Gemini recovered from a network timeout on its first primary request. An earlier broader difficult-fixture run stopped with 143 and produced no result. These are small synthetic regression runs. [Routine fixtures](live-three-arm.json) · [Mismatch fixture](live-mismatch-three-arm.json) · [11-fixture local OCR regression](local-ocr.json)

## Report and browser checks

The smoke uploaded six files, observed real historical USD/INR and EUR/INR FX, checked cross-workspace export rejection, and compared the PDF, CSV, dashboard, proof and assistant fingerprints. The filtered report regression separately checks known tax and verified net spending against CSV and dashboard output with controlled FX. [Smoke result](local-smoke.json)

The PDF layout fixture rendered 24 synthetic transactions in three pages. The merchant column included French, Japanese, Hindi, Arabic and Korean names. Inspection covered rendered glyphs, repeated table headings, page breaks and the final source ID. [Statement cover and ledger](statement-page-1.jpg)

Chromium exercised uploads, original download, zoom, rotation, evidence selection, review filtering, saving, chart drilldown and both downloads. [Landing](landing-desktop.jpg) · [Overview desktop](overview-desktop.jpg) · [Overview tablet](overview-tablet.jpg) · [Overview mobile](overview-mobile.jpg) · [Studio desktop](studio-desktop.jpg) · [Studio mobile](studio-mobile.jpg)
