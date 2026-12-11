# Owner setup

Phase 0 found no configured AI, Supabase, Render or Vercel credentials. GitHub is authenticated for the authorized public repository. The local build can continue using genuine OCR. The hosted AI gate requires an account-backed extraction.

| Service | Owner action | Verification |
| --- | --- | --- |
| Gemini | Create a key in an unbilled project at [AI Studio](https://aistudio.google.com/apikey). Check account model access, structured output support and project limits. Put the key and exact model in ignored `.env` as `GEMINI_API_KEY` and `GEMINI_MODEL`. Set `AI_FREE_TIER_CONFIRMED=true` only after checking the selected routes and leave paid routes disabled. | Run the sample-only feasibility command in the README. |
| Groq or OpenRouter | Optional. Use [Groq Console](https://console.groq.com/keys) or [OpenRouter](https://openrouter.ai/keys). Configure an exact free-eligible vision or text model and the matching server key. OpenRouter models must have an explicit `:free` ID and pass catalog pricing and capability checks. | Set the preferred provider and repeat the sample-only feasibility command. |
| Supabase | Create a free project with a private `receipts` bucket. Set `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` on the server only. Use an SSL pooler URL if required. | Run migration and readiness checks in the deployment guide. |
| Render and Vercel | Connect the authorized repo in the owner accounts and provision the documented free/Hobby services. Supply server secrets through the host dashboards. | Run the public smoke against the deployed URLs and verify both from an incognito session. |

Use synthetic or explicitly permitted public inputs. Free AI project terms may allow provider use of submitted data. Keep keys out of chat, git, and frontend config.
