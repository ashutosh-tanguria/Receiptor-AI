"""Fresh synthetic smoke for a real Receiptor API, with an optional hosted-mode requirement."""

import argparse
import csv
import io
import json
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "fixtures" / "samples"


def synthetic_jpg() -> bytes:
    image = Image.new("RGB", (900, 700), "#fffefa")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=29)
    invoice = "CHK-" + uuid4().hex[:9]
    for index, line in enumerate(
        [
            "SYNTHETIC SAMPLE - SMOKE TEST",
            "Harbor Street Bistro",
            f"Invoice: {invoice}",
            "Date: 2025-06-13",
            "Currency: USD",
            "Lunch x 2 @ 20.00 = 40.00",
            "Subtotal: 40.00",
            "Tax exclusive: 2.30",
            "TOTAL USD 42.30",
        ]
    ):
        draw.text((52, 46 + index * 62), line, font=font, fill="#0b1d15")
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=94)
    return buffer.getvalue()


def check(value, message):
    if not value:
        raise RuntimeError(message)


def run(args):
    with httpx.Client(base_url=args.api.rstrip("/"), timeout=60, follow_redirects=False) as client:
        readiness = client.get("/ready").raise_for_status().json()
        check(readiness["ocr"], "Tesseract is unavailable")
        if args.require_hosted:
            check(
                readiness["mode"] == "configured_live" and readiness.get("storage") == "private_bucket",
                "Backend is not in hosted mode with a validated private bucket",
            )
        if args.require_live:
            check(readiness["ai_configured"], "No live provider is configured")
        if args.web:
            response = httpx.get(args.web, timeout=60, follow_redirects=True).raise_for_status()
            check("Receiptor AI" in response.text, "Frontend responded without Receiptor AI")
            preflight = client.options(
                "/api/workspaces",
                headers={
                    "Origin": args.web.rstrip("/"),
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            check(
                preflight.headers.get("access-control-allow-origin") == args.web.rstrip("/"),
                "Frontend origin does not match API CORS",
            )
        workspace = client.post(
            "/api/workspaces", json={"name": "Synthetic smoke", "reporting_currency": "INR"}
        )
        work = workspace.raise_for_status().json()
        api = f"/api/workspaces/{work['id']}"
        auth = {"Authorization": f"Bearer {work['token']}"}
        other = None

        def receipt(row):
            return client.get(f"/api/receipts/{row['id']}", headers=auth).raise_for_status().json()

        def summary():
            return client.get(f"{api}/analytics", headers=auth).raise_for_status().json()

        try:
            other = (
                client.post("/api/workspaces", json={"name": "Synthetic isolation check"})
                .raise_for_status()
                .json()
            )
            other_auth = {"Authorization": f"Bearer {other['token']}"}
            files = [("files", ("new-bistro.jpg", synthetic_jpg(), "image/jpeg"))]
            for name in (
                "hotel_fr.pdf",
                "scan_pdf.pdf",
                "clean_gst.png",
                "duplicate_exact.png",
                "cropped_total.png",
            ):
                mime = "application/pdf" if name.endswith(".pdf") else "image/png"
                files.append(("files", (name, (FILES / name).read_bytes(), mime)))
            uploaded = client.post(f"{api}/documents", files=files, headers=auth).raise_for_status().json()
            check(
                len(uploaded["files"]) == len(files)
                and all(item.get("receipt_id") for item in uploaded["files"]),
                "A file was not queued successfully",
            )
            started = time.monotonic()
            while time.monotonic() - started < args.wait:
                snap = summary()
                settled = snap["rows"] and all(
                    row["job"]["state"] not in ("queued", "processing") for row in snap["rows"]
                )
                required = [
                    row for row in snap["rows"] if row["filename"] in {"new-bistro.jpg", "hotel_fr.pdf"}
                ]
                if settled and len(required) == 2 and all(row["fx"] for row in required):
                    break
                time.sleep(1.3)
            rows = {row["filename"]: row for row in snap["rows"]}
            jpg, clean, scan, hotel, cropped, copy = (
                rows[name]
                for name in (
                    "new-bistro.jpg",
                    "clean_gst.png",
                    "scan_pdf.pdf",
                    "hotel_fr.pdf",
                    "cropped_total.png",
                    "duplicate_exact.png",
                )
            )
            check(
                (jpg["total"], jpg["currency"], jpg["date"]) == ("42.30", "USD", "2025-06-13"),
                "New JPG failed source extraction",
            )
            check(
                jpg["fx"] and jpg["fx"]["base"] == "USD" and jpg["fx"]["observed_date"] <= jpg["date"],
                "New JPG has no valid historical USD→INR rate",
            )
            check(
                Decimal(hotel["total"] or 0) == 120 and hotel["currency"] == "EUR" and hotel["fx"],
                "French PDF fields or historical FX are unavailable",
            )
            check(
                scan["total"] is not None and Decimal(scan["total"]) == 700,
                "Scanned PDF total is unavailable",
            )
            check(cropped["total"] is None and "MISSING_TOTAL" in cropped["flags"], "Crop did not abstain")
            check(copy["inclusion"] == "excluded", "Exact duplicate was included")
            preview = f"/api/receipts/{clean['id']}/preview/1"
            check(
                client.get(preview).status_code == 401
                and client.get(preview, headers=other_auth).status_code == 404
                and client.get(f"{api}/export", headers=other_auth).status_code == 404
                and client.get(f"{api}/export?format=pdf", headers=other_auth).status_code == 404
                and client.get(preview, headers=auth).status_code == 200,
                "Preview isolation failed",
            )
            original = f"/api/receipts/{clean['id']}/original"
            check(
                client.get(original, headers=other_auth).status_code == 404
                and client.get(original, headers=auth).raise_for_status().content
                == (FILES / "clean_gst.png").read_bytes(),
                "Original file bytes or workspace isolation did not match",
            )
            source = receipt(clean)
            check(
                source["fields"]["total"]["evidence_ref"] in {line["id"] for line in source["evidence"]},
                "Clean total lacks a source reference",
            )
            actual_calls = [
                call for call in snap["usage"] if call["purpose"] == "extract" and call["status"] == "ok"
            ]
            if args.require_live:
                for required in (jpg, scan, hotel, clean):
                    check(
                        any(call["receipt_id"] == required["id"] for call in actual_calls),
                        f"No successful provider extraction for {required['filename']}",
                    )
            user_patch = {"revision": clean["revision"], "changes": {"category": "office", "total": "849.00"}}
            edit_url = f"/api/receipts/{clean['id']}"
            client.patch(edit_url, json=user_patch, headers=auth).raise_for_status()
            check(
                client.patch(edit_url, json=user_patch, headers=auth).status_code == 409,
                "Revision fence failed",
            )
            changed = receipt(clean)
            check(
                changed["total"] == "849.00"
                and changed["inclusion"] == "provisional"
                and "TOTAL_MISMATCH" in changed["flags"],
                "Changing the printed amount did not hold its inconsistent claim outside verified spend",
            )
            client.patch(
                edit_url, json={"revision": changed["revision"], "changes": {"total": "850.00"}}, headers=auth
            ).raise_for_status()
            answer = client.post(
                f"{api}/assistant/query", headers=auth, json={"question": "How much did I spend on office?"}
            )
            answer = answer.raise_for_status().json()
            check(
                answer["facts"]
                and answer["facts"]["amount"] == "850.00"
                and clean["id"] in {item["id"] for item in answer["citations"]},
                "Office spending citation failed",
            )
            snap = summary()
            export = client.get(f"{api}/export", headers=auth).raise_for_status()
            proof = client.get("/api/proofs/verified", headers=auth).raise_for_status().json()
            csv_rows = list(csv.DictReader(io.StringIO(export.text)))
            for kind in ("verified", "provisional"):
                total = sum((Decimal(row[f"{kind}_contribution"] or 0) for row in csv_rows), Decimal(0))
                check(total == Decimal(snap["totals"][kind]), f"{kind} CSV reconciliation failed")
            check(
                export.headers["x-receipt-fingerprint"]
                == proof["fingerprint"]
                == snap["fingerprint"]
                == answer["fingerprint"],
                "Snapshot mismatch",
            )
            report = client.get(f"{api}/export?format=pdf", headers=auth).raise_for_status()
            check(report.headers["x-receipt-fingerprint"] == snap["fingerprint"], "PDF fingerprint mismatch")
            with pdfium.PdfDocument(report.content) as pdf:
                report_text = " ".join(
                    " ".join(page.get_textpage().get_text_bounded().split()) for page in pdf
                )
            check(
                f"{snap['currency']} {snap['totals']['verified']}" in report_text
                and snap["fingerprint"] in report_text
                and "Source index" in report_text,
                "PDF snapshot contents mismatch",
            )
            return {
                "checks": {
                    "J1_fresh_files": "pass",
                    "J2_crop": "pass",
                    "J3_duplicate": "pass",
                    "J4_correction": "pass",
                    "J5_assistant": "pass",
                    "J6_csv": "pass",
                    "J6_pdf": "pass",
                },
                "require_live": args.require_live,
                "api": args.api,
                "workspace_mode": readiness["mode"],
                "storage": readiness.get("storage"),
                "workspace_isolation": "pass",
                "question_interpretation": answer["interpretation"],
                "file_count": len(rows),
                "processing_and_checks_seconds": round(time.monotonic() - started, 2),
                "providers": sorted(
                    {
                        f"{call['provider']}/{call.get('actual_model') or call['model']}"
                        for call in actual_calls
                    }
                ),
                "successful_extractions": len(actual_calls),
                "historical_fx": [
                    {
                        "pair": f"{row['fx']['base']}/{row['fx']['quote']}",
                        "requested": row["fx"]["requested_date"],
                        "observed": row["fx"]["observed_date"],
                        "rate": row["fx"]["rate"],
                    }
                    for row in (jpg, hotel)
                ],
            }
        finally:
            if args.cleanup:
                if other is not None:
                    client.delete(
                        f"/api/workspaces/{other['id']}",
                        headers={"Authorization": f"Bearer {other['token']}"},
                    ).raise_for_status()
                client.delete(api, headers=auth).raise_for_status()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--web")
    parser.add_argument("--wait", type=int, default=240)
    parser.add_argument("--synthetic-only", action="store_true", required=True)
    parser.add_argument("--require-live", action="store_true")
    parser.add_argument(
        "--require-hosted", action="store_true", help="Require HTTPS, private storage and live AI"
    )
    parser.add_argument("--cleanup", action="store_true", help="Delete only the fresh synthetic workspace")
    parser.add_argument("--output", type=Path)
    opts = parser.parse_args()
    if opts.require_hosted:
        if not opts.web or any(urlsplit(url).scheme != "https" for url in (opts.api, opts.web)):
            parser.error("--require-hosted requires HTTPS URLs for both --api and --web")
        opts.require_live = True
    data = json.dumps(run(opts), ensure_ascii=False, indent=2) + "\n"
    if opts.output:
        opts.output.parent.mkdir(exist_ok=True, parents=True)
        opts.output.write_text(data)
    print(data, end="")
