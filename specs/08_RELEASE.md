# 08 — Release, deployment, demo and submission

## Deployment
Build Docker backend from compatible Python slim image, install OCR language packs and pinned Python dependencies; bind host 0.0.0.0 and platform `$PORT`; one process/worker plus DB lease loop; no local durable data. Supabase migrations and private bucket, DB pooler if network needs, least privilege, SSL. Frontend Vercel Next build with public API base; CORS exact URL, backend secrets configured via host dashboard. Test health, worker readiness, actual uploads and cold starts. Document exact commands, runtime versions, migrations, env mapping, cleanup. If Render free tier unavailable or memory too low, verify alternate free host (e.g. HF Docker Space) and document, not silent paid upgrade. Cold start UX with bounded polling, visible retry; do not artificially keep service awake against policies. Global quotas protect live public app; labeled fixture demo can coexist but is not proof of working AI. Test fresh public access incognito. Keep repo and app/video links accessible until results Dec 20.

## Before freeze
- [ ] All M1–M7 and J1–J6 on actual public URL (not mocked).
- [ ] Mandatory arithmetic, FX and duplicate/edit/export tests green; scope isolation, private upload, limits and deletion tested.
- [ ] Selective verification + proof chips + Chaos Pack demonstrated, actual benchmark results saved or limitations stated.
- [ ] Payment extension (if shipped) passes no-double-counting tests; otherwise disabled/documented.
- [ ] Public README explains what/how/AI, setup, samples with clear license, actual links, tests, known limitations, AI assistance disclosure, libraries and attribution.
- [ ] Git history honest, clean status, no credentials, no real personal receipts, dependency lockfiles and migrations. Inspect tracked files and history for secrets. If exposed, revoke/rotate; don't just delete latest file.
- [ ] Test on clean workspace and mobile/desktop; verify source citations and report fingerprint with actual arithmetic.
- [ ] Final code commit before deadline; owner reviews all outputs.

## Demo <= 180 seconds
0:00–0:15 treasurer/freelancer problem and product pitch. 0:15–0:40 upload Chaos Pack or compact mixed sample, show actual processing (trim waiting honestly, don't imply instant). 0:40–1:10 source evidence, cropped/duplicate and targeted verification. 1:10–1:35 correction triggers recalculation; 1:35–1:55 proof chip and honest totals with historical date. 1:55–2:20 ask question, open citations, show unsupported query. 2:20–2:40 CSV sums and fingerprint. 2:40–3:00 measured evaluation and closing line (optional payment match if actually implemented, swap rather than exceed time). Do not show keys, private data, fake metrics or unfinished features as working. Record live result and actual waiting edited honestly. Owner uploads accessible video to allowed platform and checks link in incognito.

## Submission owner checklist
Deadline **Sunday Dec 13, 2026 21:00 IST**, target 19:30. Reserve final 3h. Official submission via registered account on https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026 . Choose AI for work / PS-02, public GitHub repo, public live app, <=3min public-access video, short description. Verify registration status; registration deadline was Dec 10, do not assume eligible if not registered. Owner must authorize/perform submit, confirm success before cutoff. No late changes assumed counted. Keep links public until Dec 20 results. Do not submit duplicate entries or create new accounts to evade rules.

Suggested description (edit to match actual implementation): Receiptor AI helps freelancers and small teams turn mixed-language receipts into a trustworthy expense ledger. Multimodal AI extracts structured fields, an evidence-aware agent selectively checks uncertain values, and deterministic code calculates historical currency conversions and reconciled reports. Users can correct flagged information, ask spending questions with source references, and download their report. Mention payment reconciliation only if working.

## Handoff
Provide actual local run commands, env mapping, deployed URLs if authorized, commit SHA, tested features, known blockers, evaluation results with sample sizes, remaining owner actions, and exact demo scenario. No fabricated CV bullets: use measured numbers only after eval. Possible wording: engineered a multimodal expense intelligence agent using LangGraph, source-backed extraction, deterministic FX/validation, and grounded analytics; evaluated selective re-verification vs baseline on [N] receipts with [measured results]. Do not claim regulatory compliance or worldwide novelty.
