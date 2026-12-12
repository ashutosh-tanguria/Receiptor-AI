# Deploy and verify Receiptor AI

GitHub source is public. Live Gemini extraction, Groq fallback and the private Supabase bucket passed controlled checks. Hosted PostgreSQL and app URLs are still needed. The Docker specification and build settings are in the repository. Docker build/run awaits an available container engine.

## Supabase private persistence

1. The configured Supabase project now has a **private** `receipts` bucket, limited to JPG, PNG and PDF originals up to 10 MiB. Reuse that bucket for this deployment.
2. In Supabase, select **Connect → Session pooler → URI**. Copy the complete URI with its username, pooler host, port and database. Replace the password placeholder with the database password, percent-encoding special characters, and use `?sslmode=require` (or append `&sslmode=require` if options are already present). The Storage secret and database password serve different APIs. Use the project origin for `SUPABASE_URL`. Keep these values in the ignored local `.env` and Render server secrets. The database role needs to own the app tables and run migrations. [Supabase connection strings](https://supabase.com/docs/guides/database/connecting-to-postgres)
3. Apply the versioned schema at first startup, or run it explicitly before connecting traffic.

   ```sh
   uv --directory apps/api run --frozen python -m receiptor.migrate
   ```

Originals transfer from a transactionally staged database blob to the private bucket, with scoped object keys. Authorized previews are served as JPEG through FastAPI. Guest tokens are stored as hashes in Postgres. Deletion revokes access first and retries storage cleanup. The worker also picks up workspaces after their 10-day lifetime.

## Render Docker API

1. In the owner’s Render dashboard select **New → Blueprint**, authorize the [GitHub repository](https://github.com/ashutosh-tanguria/edvince-hackathon), and confirm the **Free** Docker web service from `render.yaml`. A manual service can use repo root as Docker context and `apps/api/Dockerfile` as Dockerfile.
2. Set `PUBLIC_MODE=true`, the three Supabase settings, and the verified Gemini route with `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite` and `AI_FREE_TIER_CONFIRMED=true`. If you also want Groq fallback, configure its confirmed key and `GROQ_VISION_MODEL=qwen/qwen3.8-27b`. Keep paid routes disabled and fit the call budgets to the account’s quota. If Vercel does not yet have a URL, use the temporary `FRONTEND_ORIGIN=https://example.invalid`, then replace it with the actual Vercel origin after the next step. [Provider setup](../OWNER_SETUP.md)
3. Deploy one API process. Its DB-backed job lease survives process and host restarts. Check `/health` for liveness and `/ready` for database and OCR readiness. For public checks, `/ready` must report `storage: private_bucket`. It verifies the bucket metadata and rejects public buckets. `ai_configured` confirms configuration is present. Hosted smoke verifies actual inference and download of the private original.

   ```sh
   docker build -f apps/api/Dockerfile -t receiptor-api:local .
   docker run --rm -p 8000:10000 -e DATABASE_URL=sqlite:////tmp/receiptor.sqlite receiptor-api:local
   curl --fail http://localhost:8000/ready
   ```

Sources for host constraints and configuration. [Render Free](https://render.com/docs/free), [Blueprint reference](https://render.com/docs/blueprint-spec), [Supabase plans](https://supabase.com/pricing), [Storage access control](https://supabase.com/docs/guides/storage/security/access-control).

## Vercel frontend

1. In Vercel, select **Add New → Project**, import the same GitHub repo, set Root Directory to `apps/web`, select Next.js and Node 22.x, and use the Hobby plan if eligible.
2. Set `NEXT_PUBLIC_API_BASE_URL` to the HTTPS Render API origin shown in the service dashboard, then deploy. Copy the actual Vercel origin into Render’s `FRONTEND_ORIGIN` and redeploy the API. Set each origin without a trailing slash. Share the two deployed URLs so the hosted smoke can run.
3. Verify the homepage works from an incognito browser, then run the sample-only smoke after a cold start. Check the actual frontend and API URLs before putting them in submission materials.

   ```sh
   scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/smoke.py \
     --api https://YOUR-API-ORIGIN --web https://YOUR-WEB-ORIGIN \
     --synthetic-only --require-hosted --cleanup
   ```

The smoke uploads a newly generated synthetic JPG, a scanned PDF, a native French PDF, a receipt image, a crop and an exact repeat. It checks live extraction, real historical conversion, access from a second workspace, original download, edit revisions, citations and CSV reconciliation. Run it after cold start and after redeploying. Review desktop and mobile browser flows separately. [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Vercel monorepos](https://vercel.com/docs/monorepos).
