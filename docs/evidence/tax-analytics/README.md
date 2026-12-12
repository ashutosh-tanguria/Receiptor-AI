# Tax verification and analytics evidence

December 12, 2026 IST. Independent QA used five synthetic files supplied in the Receiptor QA Pack. The test uploaded them to a loopback application using a temporary SQLite database and the configured free Gemini route. The screenshots use synthetic receipts rendered in local Chromium.

| Synthetic receipt | Extraction and verification |
| --- | --- |
| Amber Desk Supplies | Subtotal INR 1,000.00, CGST INR 90.00 and SGST INR 90.00. Both components have separate source references. Derived tax INR 180.00, printed total INR 1,180.00, arithmetic passed. |
| Paperleaf Cafe | Tax-inclusive prices with a separate net taxable base of INR 809.52. Two source-backed tax components total INR 40.48 and reconcile to INR 850.00. |
| Copper Bowl Kitchen | After the follow-up, the INR 50.00 discount reconciled the INR 350.00 subtotal to INR 300.00. Tax remains unknown. |
| Northstar Stationery | The supported INR −150.00 refund reduced verified net spending. |
| Bistrot des Amandes | Frankfurter returned EUR/INR 100.5 for the receipt date, December 4, 2026. OCR rendered the printed TVA amount incorrectly. VAT stayed unresolved and contributed no known tax. |

The initial run used five extractions and one reread. The follow-up used two extractions and one reread. All nine Gemini calls succeeded, and both runs matched the CSV fingerprint, verified net amount and known tax. These are sample observations. [Initial live run](live-independent-qa.json) · [Follow-up](live-qa-followup.json) · [Local app smoke](local-smoke.json)

The browser checks exercised tax evidence selection, a saved amount correction and its history, receipt drill-down, date filters, reporting currency and CSV parity. [Desktop overview](dashboard-desktop.png) · [Tablet overview](dashboard-tablet.png) · [Mobile overview](dashboard-mobile.png) · [Verification Studio](tax-studio-desktop.png) · [Insights](insights-desktop.png)
