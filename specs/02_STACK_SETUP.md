# 02 — Stack, prerequisites and provider setup

## Recommended lean architecture
Next.js + React + TypeScript + Tailwind/shadcn + Lucide; TanStack Query for polling; Recharts when charts ready. FastAPI + Pydantic v2 + LangGraph + httpx; Google GenAI SDK, optional Groq SDK; PDFium (`pypdfium2`) + Pillow + Tesseract + pytesseract; RapidFuzz for text evidence, optional ImageHash, numpy only if needed. PostgreSQL (Supabase) via SQLAlchemy/psycopg, migrations (Alembic or equivalent). Private Supabase Storage. Vercel frontend, Render Docker backend; verify available free tiers and actual memory. Pytest, one live smoke script and minimal Playwright critical-path browser test. Choose compatible tested versions; commit lockfiles. No heavy local model or additional service. Single worker/concurrency 1–2 on small host; do not use Redis/Celery.

## Owner accounts
- Google AI Studio: https://aistudio.google.com/apikey — create key; inspect current free quotas and model access. Google docs https://ai.google.dev/gemini-api/docs/structured-output and https://ai.google.dev/gemini-api/docs/document-processing .
- Optional Groq: https://console.groq.com/keys — confirm exact supported vision/text model, schema support, account plan. A vision model that supports JSON mode may not support strict schema; validate response server-side. Use model list and real calls. If vision fallback fails, OCR + text extraction is permitted, clearly labeled and review low evidence. No Claude-on-Groq assumption.
- Supabase https://supabase.com/dashboard — create free project, database connection (pooler if required by network), private bucket `receipts`. Verify free limits. Never expose service role key. No public bucket.
- GitHub, Vercel, Render accounts; use owner-authorized deployments only. Render free service may sleep, local filesystem ephemeral. Check actual service availability and limits. If unavailable, use a verified free alternative such as Docker Space only if feasible; document change. Never assume paid plans.
- Frankfurter v2 no key. `GET https://api.frankfurter.dev/v2/rate/{base}/{quote}?date=YYYY-MM-DD&expand=providers`. Read actual response schema; no hardcoded rates. Methodology says previous observations may be returned within 14 days; our conservative configured app limit is 7 calendar days, disclose it, allow retry rather than current rate. Verify exact date/pair/positive decimal. Store actual provider list if returned, else label provider Frankfurter blend/unspecified, not invented. Same currency 1 with source `identity`.

## Ubuntu bootstrap (owner or approved local command)
```sh
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-fra tesseract-ocr-jpn
python3 --version; node --version; npm --version; git --version; tesseract --version; tesseract --list-langs
```
Use compatible Python 3.11/3.12 or verified newer version; Node supported LTS compatible with Next release. No sudo without authorization. Use venv and npm lockfile; limit build parallelism. Docker optional locally but backend image should install required OCR packs. Fonts used in synthetic fixtures are not required in app unless generating own data. Never bundle font files from machine.

## API usage policy
Expected batch of 10 one-receipt documents: ~10 primary calls, 0–10 targeted checks (normally 2–4 target, not measured), bounded fallback/retry, ~1 call/question; one FX per unique pair/date. Multi-page or history doc may require additional bounded calls; count them. Configurable global/day and per-workspace call caps derived from actual quotas; atomic quota reservation before call including retries, per-IP upload caps, max batch 10 files, max 10MB/file, 5 PDF pages, bounded decoded pixel count, max history rows 50. Retry transient 429/5xx/timeouts with limited backoff and honor Retry-After; never retry nontransient auth/config errors indefinitely. Do not rotate keys/accounts to dodge quota. No paid API silently. If all providers fail, show retryable and keep file. If quota unavailable for judges, show clearly labeled seeded demonstration separately; mandatory live path remains required.

## Secrets and configuration
Root `.env.example` is a template; agent may map variables to appropriate backend/frontend env files and document exact path. Ignore actual `.env*` except example. Use `GEMINI_MODEL`, `GROQ_VISION_MODEL`, `GROQ_TEXT_MODEL` only after real capability tests. Choose model dynamically in gate then pin exact ID in local/server config. Public frontend only `NEXT_PUBLIC_API_BASE_URL`. Never echo secret values in logs or commit. Account-specific live quotas, actual cost, memory and availability are unverified until G0/G4.
