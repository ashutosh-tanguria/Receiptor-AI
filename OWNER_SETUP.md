# Owner setup

Choose one free-eligible AI provider and keep its key in the ignored root `.env` for local testing. Set the same server values in Render for the hosted app. GitHub is authenticated for the authorized public repository.

| Service | Owner action | Verification |
| --- | --- | --- |
| Gemini | Create a key in an unbilled project at [AI Studio](https://aistudio.google.com/apikey). Check whether `gemini-3.5-flash-lite` is available to that project under Standard free limits. Put the key and pinned model in `GEMINI_API_KEY` and `GEMINI_MODEL`. Set `AI_FREE_TIER_CONFIRMED=true` after checking the route and leave paid routes disabled. [Model and pricing](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) | Run the discovery and four-sample evaluation below. |
| Groq or OpenRouter | Groq documents `qwen/qwen3.8-27b` for vision and JSON mode. Set `GROQ_API_KEY` and `GROQ_VISION_MODEL` if the free account supports it. The public OpenRouter catalog listed `google/gemma-4-26b-a4b-it:free` as a candidate supporting image input and JSON mode. Set `OPENROUTER_API_KEY` and `OPENROUTER_VISION_MODEL` for a catalog-confirmed free model. Set `AI_PRIMARY_PROVIDER` to `groq` or `openrouter` when using it first. [Groq Console](https://console.groq.com/keys), [Groq vision](https://console.groq.com/docs/vision), [OpenRouter keys](https://openrouter.ai/keys), [OpenRouter model](https://openrouter.ai/google/gemma-4-26b-a4b-it:free) | Run discovery and the same sample evaluation. Account access and real structured output are checked by the sample run. |
| Supabase | Create a free project with a private `receipts` bucket. Set `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` on the server only. Use an SSL pooler URL if required. | Run migration and readiness checks in the deployment guide. |
| Render and Vercel | Connect the authorized repo in the owner accounts and provision the documented free/Hobby services. Supply server secrets through the host dashboards. | Run the public smoke against the deployed URLs and verify both from an incognito session. |

Use synthetic or explicitly permitted public inputs. Free AI project terms may allow provider use of submitted data. Keep keys out of chat, git, and frontend config.

From the repository root, discover the pinned routes without spending inference quota, then test a clean image, French PDF, Japanese receipt and scanned PDF.

```sh
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode discover
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode paired --limit 4 --synthetic-only
```

Model metadata is a preflight check. The evaluation records actual request outcomes, resolved provider models and reported token usage. Start with one provider, then compare routes only if the available quota allows it.
