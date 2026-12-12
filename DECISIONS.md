# Decision log

- Locked: PS-02 Receiptor AI. Core mandatory features and selective verification before optional payment history. Stack in 02 is proposed; choose actual provider model after G0. PDFium preferred over PyMuPDF to simplify licensing review. Confidence heuristic not probability; hash snapshot consistency not truth. Separate canonical expenses from sources if reconciliation extension ships.
- Actual live provider access, model IDs, quotas, deploy availability, latency and accuracy not verified. Record changes here with date, reason, alternatives, effect on requirements and test evidence.

## 2026-12-12 IST

- Keep an OCR-only local path that processes uploaded originals, uses real OCR evidence and abstains when labels are unsupported. The Chaos Pack uses that path with synthetic originals and zero model calls. Public mode preserves the source and exposes a retry if a configured provider fails.
- Use SQLAlchemy with versioned schema initialization, PostgreSQL and private Supabase originals in public mode, and SQLite with private database blobs locally. Retain a bounded original blob until the worker stores it in the private bucket. Scrub request/processing errors before displaying or logging.
- Use a focused CSS and Tailwind design system with Lucide and self-hosted font packages. Charts use canonical backend groups and CSS bars. This keeps the visualization layer small and preserves one financial calculation path.
- Frankfurter v2 can publish Saturday observations, and on the tested 2026-11-28 USD/INR request it did. Use the returned blended date and retain the expanded provider data, validating the exact pair, date window and positive rate.

- Use PostgreSQL advisory locking and versioned schema steps for migration. The second step adds persistent FX request attempts. Network errors keep FX pending, schedule bounded historical retries, and expose a user-triggered retry when attempts are exhausted.
- Keep raw bytes and rendered pages in the graph's per-run context. The graph state carries JSON-serializable field claims, source references, flags and results. The worker job record handles durable recovery and fencing.
- Count exact file copies once. Explicit keep-both is available for nonidentical candidate records. Payment and history sources remain outside spend pending the optional reconciliation gate.
- The local visual finish includes desktop, mobile, tablet and a dark appearance. The public gate remains open because account credentials and hosting authorization are still needed.
- Model selection uses pinned IDs, catalog metadata and bounded adapter fallbacks. OpenRouter also requires catalog zero pricing and a request-side zero price cap. Gemini and Groq account pricing requires owner confirmation and real inference can still fail after a successful catalog preflight. [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite), [Groq models](https://console.groq.com/docs/models), [OpenRouter catalog](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties)
- Migration 3 revokes Data API roles' grants on app tables without changing project defaults or touching other tables. Storage verifies that its bucket is private before writes. [Supabase API grants](https://supabase.com/docs/guides/api/securing-your-api)
- The Chaos Pack guide opens actual receipt records from the synthetic batch. It uses OCR and deterministic validation with live historical FX, so the recorded demonstration can distinguish local processing from the future hosted provider run.
- Live Gemini rejected the bounded structured-output schema at serving time. The adapter keeps the field types and object structure in the request, and Pydantic still enforces length, numeric and array bounds on every response.
- The live mismatch fixture showed that allowing the model to omit breakdown metadata could suppress a financial warning. Source-backed subtotal, visible tax and adjustments now feed validation when the model omits them. The original printed total stays in the record and a mismatch requires review.
- The verified Supabase project origin had been entered as a REST endpoint. Settings normalize recognized REST and Storage suffixes to the origin. Real Storage tests passed on the new private bucket. A complete database connection URI is still required independently.


## Review workstation and PDF statement

- Treat separate OCR regions as evidence of distinct same-rate tax charges. A matching PDF text-layer copy does not create another charge. The French VAT crop uses bounded OCR with two preprocessing and language settings. Admit a new reading only when they agree on the amount and tax type, and retain the original OCR reading.
- Render PDF and CSV from the same authorized Decimal snapshot. Use fpdf2 with HarfBuzz and system DejaVu/Noto fonts for multilingual merchant names. Link rows to full source IDs in the report index. Keep both export formats private and attach the snapshot fingerprint. [fpdf2 Unicode support](https://py-pdf.github.io/fpdf2/Unicode.html)
- Expose the workspace call cap and whether the shared service cap was reached. Keep per-workspace polling slow while idle and pause it for hidden tabs.
- The continuation brief places the local PDF in scope ahead of deployment. Public hosting and hosted judge verification require owner authorization. Payment-source migration and matching follow the hosted core gate.
