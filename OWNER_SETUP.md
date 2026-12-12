# Owner setup

Gemini and Groq passed live synthetic checks and the Supabase Storage secret passed a private bucket test. The existing PostgreSQL URI passed a read-only connection check on December 12. Production migrations and hosting await owner authorization. GitHub is authenticated for the authorized public repository.

| Service | Owner action | Verification |
| --- | --- | --- |
| Gemini | Reuse the confirmed unbilled project and pinned `GEMINI_MODEL=gemini-3.1-flash-lite` with the existing server key. Set `AI_FREE_TIER_CONFIRMED=true` and leave paid routes disabled. [Model and pricing](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) | Live extraction worked on all 11 synthetic benchmark receipts. |
| Groq or OpenRouter | Groq documents `qwen/qwen3.8-27b` for vision and JSON mode. Set `GROQ_API_KEY` and `GROQ_VISION_MODEL` if the free account supports it. The public OpenRouter catalog listed `google/gemma-4-26b-a4b-it:free` as a candidate supporting image input and JSON mode. Set `OPENROUTER_API_KEY` and `OPENROUTER_VISION_MODEL` for a catalog-confirmed free model. Set `AI_PRIMARY_PROVIDER` to `groq` or `openrouter` when using it first. [Groq Console](https://console.groq.com/keys), [Groq vision](https://console.groq.com/docs/vision), [OpenRouter keys](https://openrouter.ai/keys), [OpenRouter model](https://openrouter.ai/google/gemma-4-26b-a4b-it:free) | Run discovery and the same sample evaluation. The current catalog rejected the optional `llama-3.3-70b-versatile` text pin. The configured Qwen fallback remained discoverable. The sample run verifies actual structured output. |
| Supabase | Reuse the verified private `receipts` bucket. Reuse the verified `DATABASE_URL` for the **Session pooler** with SSL required. If it changes, use the full **Connect → Session pooler → URI** and the URL-encoded database password. Keep that URI, the project URL and the already configured Storage secret on the server. | After updating the URI, run migration and readiness checks in the deployment guide. |
| Render and Vercel | Connect the authorized repo in the owner dashboards and provision the documented Free/Hobby services. Supply server secrets only through Render. The dashboard flow uses the owner's signed-in accounts. [Deployment steps](docs/DEPLOYMENT.md) | Share the public origins for hosted smoke and incognito verification. |

Use synthetic or explicitly permitted public inputs. Free AI project terms may allow provider use of submitted data. Keep keys out of chat, git, and frontend config.

From the repository root, discover the pinned routes without spending inference quota, then test a clean image, French PDF, Japanese receipt and scanned PDF.

```sh
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode discover
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode paired --limit 4 --synthetic-only
```

Model metadata is a preflight check. The evaluation records actual request outcomes, resolved provider models and reported token usage. Start with one provider, then compare routes only if the available quota allows it.


## Optional Telegram owner setup

1. Create your test bot with `/newbot` in BotFather and copy its token into the ignored server `.env`. Set `TELEGRAM_BOT_USERNAME` without the leading @.
2. Use `TELEGRAM_ENABLED=true` and `TELEGRAM_MODE=polling`. Start the API and one polling process with the same local database URI. Keep the API worker running so accepted files are processed.
3. Open **Capture → Telegram capture** in a standard workspace and create a pairing link. Open it in your authorized private test chat and press Start within ten minutes. Post one synthetic photo and one PDF, then check their acknowledgements and `/status <reference>`. `/report` sends the workspace CSV to that paired chat.

```sh
DATABASE_URL=sqlite:////absolute/path/to/receiptor-telegram-test.sqlite \
  scripts/dev-ocr.sh uv --directory apps/api run --frozen python -m receiptor.telegram_poll
```

Configure the backend with the same `DATABASE_URL` and Telegram settings. Stop the polling consumer before switching to webhook mode. The hosted route accepts Telegram updates at `/api/telegram/webhook` with the official secret header and a server-only `TELEGRAM_WEBHOOK_SECRET`. Generate the separate secret with `openssl rand -hex 24`. Register the webhook only after the HTTPS service is approved and ready. The Bot API supports one delivery mode at a time. [Telegram Bot API](https://core.telegram.org/bots/api)
