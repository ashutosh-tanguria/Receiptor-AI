# Decision log

- Locked: PS-02 Receiptor AI. Core mandatory features and selective verification before optional payment history. Stack in 02 is proposed; choose actual provider model after G0. PDFium preferred over PyMuPDF to simplify licensing review. Confidence heuristic not probability; hash snapshot consistency not truth. Separate canonical expenses from sources if reconciliation extension ships.
- Actual live provider access, model IDs, quotas, deploy availability, latency and accuracy not verified. Record changes here with date, reason, alternatives, effect on requirements and test evidence.

## 2026-12-12 IST

- Keep an OCR-only local path that processes uploaded originals, uses real OCR evidence and abstains when labels are unsupported. The Chaos Pack uses that path with synthetic originals and zero model calls. Public mode preserves the source and exposes a retry if a configured provider fails.
- Use SQLAlchemy with versioned schema initialization, PostgreSQL and private Supabase originals in public mode, and SQLite with private database blobs locally. Retain a bounded original blob until the worker stores it in the private bucket. Scrub request/processing errors before displaying or logging.
- Use a focused CSS and Tailwind design system with Lucide and self-hosted font packages. Charts use canonical backend groups and CSS bars. This keeps the visualization layer small and preserves one financial calculation path.
- Frankfurter v2 can publish Saturday observations, and on the tested 2026-11-28 USD/INR request it did. Use the returned blended date and retain the expanded provider data, validating the exact pair, date window and positive rate.
