# Deploy and verify Receiptor AI

GitHub source is public. Hosted services and model access still require the owner’s accounts and confirmation. The Docker specification and build settings are in the repository. The Docker image has not been built in this workspace because there is no container engine.

## Supabase private persistence

1. Create a free Supabase project and a **private** Storage bucket named `receipts`. Keep anonymous access disabled. The bucket can limit originals to JPG, PNG and PDF, with space for a 10 MiB file.
2. Use the session pooler PostgreSQL connection string if the backend host cannot reach the direct IPv6 endpoint. Use SSL. Keep `DATABASE_URL`, the project URL and the server-side service-role API key in Render only. The database role needs to own the app tables and run migrations. The migrator enables RLS and revokes public table access.
3. Apply the versioned schema at first startup, or run it explicitly before connecting traffic.

   ```sh
   uv --directory apps/api run --frozen python -m receiptor.migrate
   ```

Originals transfer from a transactionally staged database blob to the private bucket, with scoped object keys. Authorized previews are served as JPEG through FastAPI. Guest tokens are stored as hashes in Postgres. Deletion revokes access first and retries storage cleanup. The worker also picks up workspaces after their 10-day lifetime.

## Render Docker API

1. Connect the [authorized GitHub repository](https://github.com/ashutosh-tanguria/edvince-hackathon) to Render as a Blueprint and select the free plan. Review the repo-root `render.yaml`. A manual service can use repo root as Docker context and `apps/api/Dockerfile` as Dockerfile.
2. Set `PUBLIC_MODE=true`, an exact HTTPS `FRONTEND_ORIGIN` with no trailing slash, the three Supabase settings, and one tested free AI route. Set `AI_FREE_TIER_CONFIRMED=true` only after checking eligibility in the owner account. Adjust the two app-side budgets to fit that account’s actual quota.
3. Deploy one API process. Its DB-backed job lease survives process/host restarts and does not depend on the Render filesystem. Free hosting may sleep. Check `/health` for liveness and `/ready` for database/OCR readiness. `ai_configured` means configuration is present. A live sample shows whether inference actually works.

   ```sh
   docker build -f apps/api/Dockerfile -t receiptor-api:local .
   docker run --rm -p 8000:10000 -e DATABASE_URL=sqlite:////tmp/receiptor.sqlite receiptor-api:local
   curl --fail http://localhost:8000/ready
   ```

Sources for host constraints and configuration. [Render Free](https://render.com/docs/free), [Blueprint reference](https://render.com/docs/blueprint-spec), [Supabase plans](https://supabase.com/pricing), [Storage access control](https://supabase.com/docs/guides/storage/security/access-control).

## Vercel frontend

1. Import the same GitHub repo, set Root Directory to `apps/web`, select Next.js and Node 22.x, and use the Hobby plan if the project is eligible.
2. Set `NEXT_PUBLIC_API_BASE_URL` to the exact public HTTPS Render API origin. The API’s `FRONTEND_ORIGIN` must match the chosen public frontend origin. Redeploy after changing the frontend build variable.
3. Verify the homepage works from an incognito browser, then run the sample-only smoke after a cold start. Check the actual frontend and API URLs before putting them in submission materials.

   ```sh
   scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/smoke.py \
     --api https://YOUR-API-ORIGIN --web https://YOUR-WEB-ORIGIN \
     --synthetic-only --require-live --cleanup
   ```

The smoke uploads a newly generated synthetic JPG, a scanned PDF, a native French PDF, a receipt image, a crop and an exact repeat. It checks the original values, actual conversion, source ownership, edit revisions, citations and CSV reconciliation. Review desktop and mobile browser flows separately. [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Vercel monorepos](https://vercel.com/docs/monorepos).
