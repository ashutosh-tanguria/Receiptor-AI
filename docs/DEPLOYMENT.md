# Deploy and verify Receiptor AI

The live frontend runs on Vercel and the API runs on Render with private Supabase persistence. These steps describe the existing services and how to verify changes. [Live app](https://receiptor-ai-xi.vercel.app) · [API health](https://receiptor-api.onrender.com/health)

## Supabase private persistence

1. The configured Supabase project now has a **private** `receipts` bucket, limited to JPG, PNG and PDF originals up to 10 MiB. Reuse that bucket for this deployment.
2. In Supabase, select **Connect → Session pooler → URI**. Copy the complete URI with its username, pooler host, port and database. Replace the password placeholder with the database password, percent-encoding special characters, and use `?sslmode=require` (or append `&sslmode=require` if options are already present). The Storage secret and database password serve different APIs. Use the project origin for `SUPABASE_URL`. Keep these values in the ignored local `.env` and Render server secrets. The database role needs to own the app tables and run migrations. [Supabase connection strings](https://supabase.com/docs/guides/database/connecting-to-postgres)
3. Apply schema versions 1–11 at first authorized startup, or run migrations explicitly before connecting traffic.

   ```sh
   uv --directory apps/api run --frozen python -m receiptor.migrate
   ```

Originals transfer from a transactionally staged database blob to the private bucket, with scoped object keys. Authorized previews are served as JPEG through FastAPI. Guest tokens are stored as hashes in Postgres. Deletion revokes access first and retries storage cleanup. The worker expires unclaimed guest workspaces after 10 days. Account-owned workspaces survive this expiry.

## Render Docker API

1. In the owner’s Render dashboard select **New → Blueprint**, authorize the [GitHub repository](https://github.com/ashutosh-tanguria/Receiptor-AI-EdvinceHack), and confirm the **Free** Docker web service from `render.yaml`. A manual service can use repo root as Docker context and `apps/api/Dockerfile` as Dockerfile. The blueprint sets `autoDeployTrigger: commit` for automatic deploys on the linked branch. [Render deployment settings](https://render.com/docs/blueprint-spec#autodeploytrigger)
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

The smoke uploads a newly generated synthetic JPG, a scanned PDF, a native French PDF, a receipt image, a crop and an exact repeat. It checks source-first extraction, at least one successful live AI fallback, real historical conversion, access from a second workspace, original download, edit revisions, citations and CSV reconciliation. Check that Render `/ready` reports the engineering commit and that the linked Vercel deployment succeeded. In a synthetic workspace, test **Save & Complete Verification** and **Reprocess Document**, then verify that the source bytes and single verified contribution persist. Review desktop and mobile browser flows separately. [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Vercel monorepos](https://vercel.com/docs/monorepos).


## Optional capture release checks

The web manifest and service worker ship with the frontend. Test installation on an actual compatible device over HTTPS. Confirm that a shared document waits for approval before upload and that offline mode shows the reconnect screen. The worker caches its public offline page. Private files, report responses and bearer tokens remain out of its cache.

Telegram defaults to disabled. For a hosted bot test, start with an authorized private test chat, set `TELEGRAM_MODE=webhook` and follow the owner setup before registering the HTTPS route. Confirm recreation and revocation of the pairing, one durable job for a repeated update, and authorized `/status` and `/report` commands. Free hosting sleep can delay processing. [Owner setup](../OWNER_SETUP.md#optional-telegram-owner-setup)


## Enable permanent accounts on the existing Supabase project

1. In Supabase **Authentication → URL Configuration**, set the Site URL to `https://receiptor-ai-xi.vercel.app` and allow `https://receiptor-ai-xi.vercel.app/` as a redirect. Add `http://localhost:3000/` for local testing only if needed.
2. Under **Authentication → Providers**, enable Email and configure delivery for intended recipients. Use the free project’s email delivery limits or existing authorized SMTP. Copy the project URL and the **publishable** API key from the project’s API Keys page. [Supabase redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls) · [Password and email setup](https://supabase.com/docs/guides/auth/passwords)
3. Set Render’s `SUPABASE_AUTH_PUBLISHABLE_KEY`. The API checks project identity using `SUPABASE_URL` and the Auth user endpoint. Set Vercel’s `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` to the same project. Keep the Storage service-role key server-side. Redeploy the API and then the web app. Without these Auth settings the app serves its guest workflows.
4. For Google, enable Google in Supabase and configure that project’s callback in an existing Google OAuth client. Set `NEXT_PUBLIC_SUPABASE_GOOGLE=true` in Vercel only when the provider is ready. Verify Google login, email confirmation, password recovery and sign-out using a permitted test account. [Google Auth setup](https://supabase.com/docs/guides/auth/social-login/auth-google)
5. To claim data, open **Account** from the tab that still holds the guest workspace, sign in, then select **Save this guest workspace to my account**. This attaches the existing workspace in place and revokes its guest token. A replay by the account that already owns the workspace is safe.

Migrations 9–11 add only app-owned authorization, invitation and business tables. Postgres RLS denies direct Data API access. The FastAPI server checks ownership, group membership and business roles before accessing app data.
