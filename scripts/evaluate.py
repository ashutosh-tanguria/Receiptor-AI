"""Measure local OCR regression or paired hosted extraction on the labeled synthetic files."""

import argparse
import json
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "apps" / "api"))

from sqlalchemy import select

from receiptor.config import Settings
from receiptor.db import Database, Document, Receipt, Usage, Workspace, new_token
from receiptor.documents import inspect_document
from receiptor.pipeline import DocumentRuntime, build_graph
from receiptor.providers import ProviderPool
from receiptor.schema import number

KEYS = ("merchant", "date", "currency", "total", "tax", "category")
SAMPLES = (
    "clean_gst.png",
    "hotel_fr.pdf",
    "receipt_jp.png",
    "scan_pdf.pdf",
    "usd_subscription.png",
    "cropped_total.png",
    "ambiguous.png",
    "mismatch.png",
    "refund.png",
    "blurry.png",
    "untrusted_text.png",
)


class PairedCalls:
    """Use the same primary reply for both arms of one document."""

    def __init__(self, pool):
        self.pool = pool
        self.primaries = {}

    def routes(self):
        return self.pool.routes()

    def generate(self, workspace, receipt, schema, prompt, pages, lines, purpose):
        if purpose != "extract":
            return self.pool.generate(workspace, receipt, schema, prompt, pages, lines, purpose)
        if receipt not in self.primaries:
            self.primaries[receipt] = self.pool.generate(
                workspace, receipt, schema, prompt, pages, lines, purpose
            )
        return self.primaries[receipt]


def discover_routes():
    config = Settings(database_url="sqlite:///:memory:", public_mode=False)
    pool = ProviderPool(config, Database(config))
    routes = [
        {
            "provider": route.provider,
            "model": route.model,
            "input": "vision" if route.vision else "text",
            "catalog_issue": pool.capability_issue(route),
        }
        for route in pool.routes()
    ]
    print(json.dumps({"configured_routes": routes, "inference_requests": 0}, indent=2))
    return any(route["catalog_issue"] is None for route in routes)


def evaluate(args, temp):
    ground = json.loads((BASE / "fixtures/ground_truth.json").read_text())["files"]
    config = Settings(database_url=f"sqlite:///{temp}/evaluation.sqlite", public_mode=False)
    db = Database(config)
    db.migrate()
    pool = PairedCalls(ProviderPool(config, db))
    if args.mode == "paired" and not pool.routes():
        raise SystemExit("No configured free AI provider. Run --mode ocr or complete OWNER_SETUP.md.")
    with db.session(write=True) as session:
        owner = Workspace(token_hash=new_token()[1], name="Synthetic evaluation", currency="INR")
        session.add(owner)
        session.flush()
    arms = ["single", "selective"] if args.mode == "paired" else ["ocr"]
    metrics = {arm: {key: Counter() for key in KEYS} for arm in arms}
    live_metrics = {arm: {key: Counter() for key in KEYS} for arm in arms} if args.mode == "paired" else {}
    graph = build_graph(config, pool, lambda _: None, lambda _: None)
    samples = []
    start = args.start - 1
    for name in SAMPLES[start : start + args.limit]:
        raw = (BASE / "fixtures/samples" / name).read_bytes()
        mime, pages = inspect_document(raw, config.max_pdf_pages)
        with db.session(write=True) as session:
            document = Document(
                workspace_id=owner.id, name=name, mime=mime, pages=pages, sha256="evaluation", size=len(raw)
            )
            session.add(document)
            session.flush()
            receipt = Receipt(workspace_id=owner.id, document_id=document.id)
            session.add(receipt)
            session.flush()
        results = {}
        for arm in arms:
            started = time.monotonic()
            fields = graph.invoke(
                {
                    "mime": mime,
                    "strategy": arm,
                    "demo": arm == "ocr",
                    "workspace": owner.id,
                    "receipt": receipt.id,
                },
                context=DocumentRuntime(raw),
            )
            expected = {key: ground[name]["expected"][key] for key in KEYS if key in ground[name]["expected"]}
            values = {key: fields["fields"][key]["value"] for key in KEYS}
            for key, wanted in expected.items():
                actual = values[key]
                equals = (
                    wanted is not None and actual is not None and number(wanted) == number(actual)
                    if key in ("total", "tax")
                    else wanted == actual
                ) or wanted is actual is None
                outcome = "exact" if equals else "unknown" if actual is None else "wrong_non_null"
                metrics[arm][key].update(("labeled", outcome))
                if fields["source"] == "model":
                    live_metrics[arm][key].update(("labeled", outcome))
            evidence_ids = {line["id"] for line in fields["lines"]}
            evidence_refs = [
                field["evidence_ref"] for field in fields["fields"].values() if field["evidence_ref"]
            ]
            results[arm] = {
                "fields": values,
                "expected": expected,
                "source": fields["source"],
                "provider_error": fields.get("provider_error"),
                "review": fields["result"]["review"],
                "flags": fields["result"]["flags"],
                "arithmetic": fields["result"]["arithmetic"],
                "elapsed_ms": round((time.monotonic() - started) * 1000),
                "total_evidence": fields["fields"]["total"]["evidence_ref"] is not None,
                "source_references": len(evidence_refs),
                "unresolved_references": sum(ref not in evidence_ids for ref in evidence_refs),
            }
        with db.session() as session:
            calls = [
                {
                    "provider": call.provider,
                    "model": call.model,
                    "purpose": call.purpose,
                    "outcome": call.status,
                    **call.data,
                }
                for call in session.scalars(select(Usage).where(Usage.receipt_id == receipt.id))
            ]
        samples.append({"file": name, "family": ground[name]["family"], "results": results, "calls": calls})
        samples[-1]["split"] = ground[name]["split"]
    summary = {}
    for arm in arms:
        results = [row["results"][arm] for row in samples]
        summary[arm] = {
            "fields": metrics[arm],
            "review": sum(item["review"] for item in results),
            "extraction_sources": Counter(item["source"] for item in results),
            "source_references": sum(item["source_references"] for item in results),
            "unresolved_references": sum(item["unresolved_references"] for item in results),
        }
        if arm in live_metrics:
            calls = [
                call
                for row in samples
                for call in row["calls"]
                if arm == "selective" or call["purpose"] == "extract"
            ]
            timings = [call["ms"] for call in calls if call.get("ms") is not None]
            summary[arm].update(
                live_model_fields=live_metrics[arm],
                calls=len(calls),
                median_call_ms=median(timings) if timings else None,
                input_tokens=sum(
                    call["input_tokens"] for call in calls if call.get("input_tokens") is not None
                ),
                output_tokens=sum(
                    call["output_tokens"] for call in calls if call.get("output_tokens") is not None
                ),
                calls_with_reported_tokens=sum(call.get("input_tokens") is not None for call in calls),
                call_outcomes=Counter(call["outcome"] for call in calls),
            )
    return {
        "mode": args.mode,
        "set": "synthetic regression; used during development",
        "fixture_count": len(samples),
        "summary": summary,
        "samples": samples,
        "notes": [
            "No fixture data is written to the ledger. Null and wrong non-null predictions are counted.",
            "OCR timing includes page preparation. Paired selective timing reuses the single-pass reply.",
            "Independent held-out evaluation and always-verify baseline are not included.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("ocr", "paired", "discover"), default="ocr")
    parser.add_argument("--limit", type=int, choices=range(1, len(SAMPLES) + 1), default=len(SAMPLES))
    parser.add_argument(
        "--start",
        type=int,
        choices=range(1, len(SAMPLES) + 1),
        default=1,
        help="Start at this synthetic fixture number (1-indexed)",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--synthetic-only", action="store_true")
    options = parser.parse_args()
    if options.mode == "discover":
        raise SystemExit(0 if discover_routes() else 1)
    if not options.synthetic_only:
        parser.error("evaluation requires --synthetic-only")
    with tempfile.TemporaryDirectory() as temp:
        result = evaluate(options, temp)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if options.output:
        options.output.parent.mkdir(exist_ok=True, parents=True)
        options.output.write_text(encoded)
        print(json.dumps(result["summary"], ensure_ascii=False))
    else:
        print(encoded, end="")
    if options.mode == "paired" and not any(
        item["outcome"] == "ok"
        for row in result["samples"]
        for item in row["calls"]
        if item["purpose"] == "extract"
    ):
        raise SystemExit("No successful live extraction")
