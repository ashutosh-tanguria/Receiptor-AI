# 01 — Deadline-driven execution and phase gates

Read current clock (`TZ=Asia/Kolkata date`) before each phase. At pack creation around 01:30 IST Dec 12, ~43h30 remained; do not assume that remains. Aim public submission by 19:30 Dec 13, hard deadline 21:00. Reserve last 3h for freeze/testing/README/video, plus sleep/meals (about 12h sleep if remaining window permits). Budget 24–27 focused engineering hours; estimates, not guarantee. Replan if actual remaining is lower. No P2 until P0 and essential P1 pass live.

| Phase | Focused budget | Exit evidence |
|---|---:|---|
| G0 feasibility | 1–1.5h | real model, structured outputs, OCR, PDF render, historical FX tested; account quotas recorded; blockers listed |
| G1 vertical slice | 4h | basic UI → multi-upload → structured extraction → persistent ledger → CSV, initial deployment authorized or exact owner steps; real new receipt tested |
| G2 money + review | 4h | historical FX, Decimal validation, field edits, duplicate handling, missing/unreadable flags, canonical totals, tests |
| G3 agent + assistant | 4h | LangGraph conditional route, evidence matching, review states, bounded retries, typed Q&A and real receipt links |
| G4 UI + mandatory live gate | 3.5h | complete seven requirements on deployed app; responsive Verify Studio, proof chips and honest totals; cold-start/refresh check |
| G5 eval + chaos | 2.5h | synthetic fixtures, measured A/C eval, tests; B if quota permits; documented actual results |
| G6 extensions | 2–4h max | payment screenshot, conservative receipt matching, then history/CSV; simple charts/policy if time; optional features cut on deadline pressure |
| G7 release | 3h | live regression, public README, video storyboard/recording, owner submission before target |

## G0 precise gate
- Check local memory, Python, Node, npm, git, tesseract languages and PDFium import. List available Gemini models with configured key without printing secrets. Choose supported multimodal model with schema output and verified free plan; set actual model ID. Test optional Groq vision/text separately; model availability and quota are account-specific. No keys → explicit blocker, implement deterministic local engine and provider adapters with labeled test doubles; resume live gate when owner supplies credentials. No automatic paid upgrades.
- Run real extraction on `clean_gst.png`, `hotel_fr.pdf`, `receipt_jp.png`, `scan_pdf.pdf`, `cropped_total.png`, `blurry.png` (or comparable sample) and exact duplicate. Verify clean critical fields against `ground_truth.json`, ensure missing total null, ambiguous currency not guessed, OCR evidence not fabricated. If image model cannot handle PDF directly, render pages and send supported images together. Try a tested fallback (OCR+text or vision) if needed. Do not silently drop required PDF/image support.
- Fetch historical USD→INR, EUR→INR, JPY→INR for a past fixture date; one weekend; same currency bypass. Validate pair, positive rate, observed date <= requested and staleness policy. Save sanitized sample metadata, actual status and latency, not keys.
- G0 go: at least one actual provider works on image and scanned PDF, clean total/currency/date correctly extracted or honestly reviewed, cropped input abstains/flags, real FX works. If not, document exact blockers; time-box provider fixes. No fabricated go status.

## G1/G2/G3/G4 acceptance
G1 deploy early; local mock does not fulfill live gate. G2 all deterministic arithmetic and correction regression tests green. G3 check at most one targeted verification for each receipt, stable job state on errors, assistant rejects unsupported inputs. G4 run six official flows on fresh workspace and unknown sample receipt, plus isolation, failure, screenshot, PDF and mobile viewport. Save actual results in status.

## Cut order
Cut Telegram/email, PDF export, trip grouping, cost split, advanced policy, bank PDF parsing, history CSV, perceptual hash, complex chart polish, separate audit/eval screens, always-verify baseline B if quota insufficient. Keep single payment screenshot and matching only if mandatory flows + essential innovations are stable. Do not sacrifice CSV, live AI, correction, evidence, historical FX, duplicate warning or assistant citations. No extra UI routes for features not implemented. If P0 fails near deadline, fix blocker and disclose limitations rather than hiding them.
