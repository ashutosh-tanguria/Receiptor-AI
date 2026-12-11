# Receiptor AI

Receiptor AI turns receipt images and PDFs into a source-linked expense ledger. It helps freelancers, treasurers and small teams review expenses in a common reporting currency, answer spending questions, and export the figures and receipt references used in those answers.

Edvinci AI Hackathon 2026 · AI for Work · PS-02 · Solo entry. [Authorized source repository](https://github.com/ashutosh-tanguria/edvince-hackathon), [Competition rules](https://www.edvinci.com/hackathons/edvinci-ai-hackathon-2026/rules).

The local app processes newly uploaded files using genuine Tesseract OCR and rules. The synthetic Chaos Pack exercises the same source path. Hosted AI inference, Supabase and the public application require owner setup. [Owner setup](OWNER_SETUP.md), [Build status](BUILD_STATUS.md).

## Run locally

Tested with Node 22.22.1, Python 3.12.14, uv 0.13.10 and Tesseract 5.5.0. Install Tesseract with English, French, Hindi and Japanese packs on your host. The local workspace uses SQLite and persists in `.receiptor/`. Run the API and Next.js frontend in two terminals from the repository root.

```sh
uv sync --project apps/api --python 3.12 --frozen
npm --prefix apps/web ci

# Terminal 1
scripts/dev-ocr.sh uv --directory apps/api run --frozen uvicorn receiptor.main:app --host 127.0.0.1 --port 8000 --no-access-log

# Terminal 2
npm --prefix apps/web run dev -- --hostname 127.0.0.1
```

Open [the local UI](http://localhost:3000). To enable external providers, fill a gitignored root `.env` using [.env.example](.env.example) and confirm free eligibility with the account owner. Put only `NEXT_PUBLIC_API_BASE_URL` in `apps/web/.env.local` if using a different backend origin. The [deployment guide](docs/DEPLOYMENT.md) covers Render, PostgreSQL, Supabase and Vercel.

## Try the workflow

1. Choose **Try the Chaos Pack** to load the supplied synthetic documents, or **Start workspace** and batch upload JPG, PNG and PDF samples from [fixtures/samples](fixtures/samples).
2. In **Verification Studio**, use a field’s source control to jump to the OCR region or supporting PDF text. Review unresolved fields and edit or confirm values. Exact copies are preserved and counted once.
3. Open the **Verified spending** proof on Overview. Follow a receipt, inspect its historical FX, and compare the fingerprint with the report.
4. Ask **How much did I spend on food?** in Assistant and follow a citation. In Reports, download a CSV containing verified, provisional, excluded and unresolved entries.

Screenshots from the local production build. [Overview](docs/evidence/desktop-overview.png), [Verification Studio](docs/evidence/desktop-studio.png), [Proof drawer](docs/evidence/desktop-proof.png), [Mobile review](docs/evidence/mobile-studio.png).

## How it works

```mermaid
flowchart LR
    A[Next.js workspace] --> B[FastAPI intake and durable job]
    B --> C[PDFium and Tesseract]
    C --> D[Structured extraction]
    D --> E[Source matching and Decimal checks]
    E -->|Uncertain fields| F[One targeted reread]
    F --> G[Resolve or request human review]
    E -->|Evidence-supported| G
    G --> H[Historical FX and duplicate policy]
    H --> I[Canonical ledger snapshot]
    I --> J[Overview, proof, assistant and CSV]
```

The Gemini, Groq and OpenRouter adapters use validated structured responses and are selected by capability. Image-only PDFs are rendered as bounded pages for vision and OCR. The graph limits targeted rereads to one per receipt. Printed amounts require matching source context for high confidence. The assistant maps questions to validated read-only query parameters and renders amounts from the same ledger used by CSV.

Frankfurter v2 supplies historical reference rates. Per-receipt conversion uses Decimal and ISO currency precision with half-up rounding. The proof drawer records requested and observed dates and the reference source. Snapshot fingerprints identify the row revisions and reporting scope used across outputs.

## Verification

```sh
scripts/dev-ocr.sh uv --directory apps/api run --frozen pytest -q
uv --directory apps/api run --frozen ruff check receiptor tests ../../scripts
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
npm --prefix apps/web exec -- playwright install chromium
npm --prefix apps/web run test:e2e
scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --synthetic-only
```

- Eighteen backend tests and three production Chromium journeys passed. Browser views covered desktop, tablet and mobile. [Verification evidence](docs/evidence/README.md)
- Local fresh-input smoke passed six judge-style checks across six files, including a new synthetic JPG, scanned and native PDFs, live USD/EUR reference rates, revision fencing, citation and CSV reconciliation. [Smoke results](docs/evidence/local-smoke.json)
- Genuine OCR matched 48 labeled field checks across 11 synthetic fixtures used during development. Four documents were routed to review. This measures a regression set. Separate held-out and hosted model results remain open. [OCR results](docs/evidence/ocr-regression.json)
- After adding a verified free provider, run `scripts/dev-ocr.sh apps/api/.venv/bin/python scripts/evaluate.py --mode paired --synthetic-only` to measure single-pass and selective extraction on shared primary responses. Account quota may limit the run.

## Privacy and known limits

Use synthetic or explicitly permitted samples. Configured providers can receive rendered receipt pages or OCR text under their data terms. Guest authorization persists in this tab. Workspaces can be deleted and expire after 10 days. Public mode requires HTTPS, PostgreSQL and a private Supabase bucket. Confidence is heuristic, and FX rates are reporting references. Heavily blurred documents, ambiguous formatting and multiple unrelated receipts in one PDF can require human review. Payment and credit documents are held outside spending. Payment reconciliation and transaction history imports are deferred.

## Attribution and AI assistance

The owner supplied the original product direction, development pack and synthetic fixtures. The pack includes a Claude-generated planning blueprint. OpenAI Codex implemented the application during the competition window, including frontend, backend, tests, design and deployment preparation. [Supplied technical references](reference/SOURCES.md)

Main dependencies include Next.js and React (MIT), Tailwind CSS (MIT), Lucide (ISC), FastAPI (MIT), Pydantic (MIT), SQLAlchemy (MIT), LangGraph (MIT), Google Gen AI SDK (Apache-2.0), Tesseract (Apache-2.0), Pillow (HPND), and PDFium/pypdfium2 (BSD/Apache-2.0 licensing and bundled notices). The Inter and Instrument Serif typefaces use SIL OFL 1.1. Synthetic receipt data came from this pack. No external receipt corpus is bundled. [PDFium licensing](https://github.com/pypdfium2-team/pypdfium2), [Frankfurter data and methodology](https://frankfurter.dev/methodology/).
