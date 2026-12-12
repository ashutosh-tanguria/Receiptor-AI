# Owner setup

Gemini and Groq passed live synthetic checks and the Supabase Storage secret passed a private bucket test. The remaining local configuration issue is the complete PostgreSQL Session pooler URI. GitHub is authenticated for the authorized public repository.

| Service | Owner action | Verification |
| --- | --- | --- |
| Gemini | Reuse the confirmed unbilled project and pinned `GEMINI_MODEL=gemini-3.1-flash-lite` with the existing server key. Set `AI_FREE_TIER_CONFIRMED=true` and leave paid routes disabled. [Model and pricing](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) | Live extraction worked on all 11 synthetic benchmark receipts. |
| Groq or OpenRouter | Groq documents `qwen/qwen3.8-27b` for vision and JSON mode. Set `GROQ_API_KEY` and `GROQ_VISION_MODEL` if the free account supports it. The public OpenRouter catalog listed `google/gemma-4-26b-a4b-it:free` as a candidate supporting image input and JSON mode. Set `OPENROUTER_API_KEY` and `OPENROUTER_VISION_MODEL` for a catalog-confirmed free model. Set `AI_PRIMARY_PROVIDER` to `groq` or `openrouter` when using it first. [Groq Console](https://console.groq.com/keys), [Groq vision](https://console.groq.com/docs/vision), [OpenRouter keys](https://openrouter.ai/keys), [OpenRouter model](https://openrouter.ai/google/gemma-4-26b-a4b-it:free) | Run discovery and the same sample evaluation. Account access and real structured output are checked by the sample run. |
| Supabase | Reuse the verified private `receipts` bucket. Update `DATABASE_URL` with the full **Connect → Session pooler → URI** and the URL-encoded database password, with SSL required. Keep that URI, the project URL and the already configured Storage secret on the server. | After updating the URI, run migration and readiness checks in the deployment guide. |
| Render and Vercel | Connect the authorized repo in the owner dashboards and provision the documented Free/Hobby services. Supply server secrets only through Render. The dashboard flow uses the owner's signed-in accounts. [Deployment steps](docs/DEPLOYMENT.md) | Share the public origins for hosted smoke and incognito verification. |

Use synthetic or explicitly permitted public inputs. Free AI project terms may allow provider use of submitted data. Keep keys out of chat, git, and frontend config.

From the repository root, discover the pinned routes without spending inference quota, then test a clean image, French PDF, Japanese receipt and scanned PDF.

```sh
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode discover
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode paired --limit 4 --synthetic-only
```

Model metadata is a preflight check. The evaluation records actual request outcomes, resolved provider models and reported token usage. Start with one provider, then compare routes only if the available quota allows it.
