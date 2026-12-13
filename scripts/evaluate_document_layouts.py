"""Run a labeled layout challenge through real OCR without cloud inference."""

import argparse
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from receiptor.config import Settings
from receiptor.documents import evidence, prepare
from receiptor.evidence import local_extract, match_fields
from receiptor.finance import finance, supported_metadata
from receiptor.payments import extract_document

# Fictional names and references. These labels are read only after extraction and validation.
CASES = (
    (
        "marketplace-final",
        "store",
        "Maple Market",
        [
            "TAX INVOICE",
            "Invoice No: MM-1042",
            "Invoice Date: 05 Dec 2026",
            "Currency: INR",
            "Taxable value: 500.00",
            "CGST 9%: 45.00",
            "SGST 9%: 45.00",
            "Invoice Total INR 590.00",
        ],
        {"kind": "invoice", "total": "590.00", "currency": "INR"},
    ),
    (
        "marketplace-order",
        "store",
        "Amber Commerce",
        [
            "Order Cancelled",
            "Order number: AMB-480",
            "Date: 2026-12-05",
            "Currency: INR",
            "Order Total INR 1,120.00",
            "Refund due within 5 business days",
        ],
        {"kind": "order_confirmation", "total": "1120.00", "currency": "INR"},
    ),
    (
        "wallet-screen",
        "wallet",
        "Bluejay Wallet",
        [
            "Payment successful  ·  UPI",
            "Paid to Juniper Cafe",
            "₹ 275.50",
            "Date: 07 Dec 2026, 10:24",
            "UPI Transaction ID: ALC202612070104",
        ],
        {
            "kind": "payment",
            "payments": [
                {
                    "merchant": "Juniper Cafe",
                    "amount": "275.50",
                    "currency": "INR",
                    "status": "successful",
                    "direction": "outgoing",
                }
            ],
        },
    ),
    (
        "minttransfer-credit-recreated",
        "wallet",
        "MintTransfer",
        [
            "Payment successful",
            "Received from Synthetic Sender",
            "₹ 5,000.00",
            "Date: 07 Dec 2026",
            "Transaction ID: MINT0123456",
            "Available balance: INR 13,750.00",
        ],
        {
            "kind": "payment",
            "payments": [
                {
                    "merchant": "Synthetic Sender",
                    "amount": "5000.00",
                    "currency": "INR",
                    "status": "successful",
                    "direction": "incoming",
                }
            ],
        },
    ),
    (
        "wallet-cropped",
        "wallet",
        "Garnet Pay",
        [
            "Payment pending",
            "Paid to Cedar Books",
            "Amount: 250.00",
            "Date: 07/12/2026",
            "Reference: ***7031",
        ],
        {
            "kind": "payment",
            "payments": [
                {
                    "amount": "250.00",
                    "currency": None,
                    "date": None,
                    "status": "pending",
                    "direction": "outgoing",
                }
            ],
        },
    ),
    (
        "week-history",
        "history",
        "Oriel Payments",
        [
            "Transaction History",
            "2026-12-06",
            "Ridge Market",
            "INR 80.50 | Debit | Success",
            "Ref: ORIEL000136",
            "2026-12-07",
            "Westfield Studio",
            "INR 80.50 | Debit | Failed",
            "Ref: ORIEL000137",
            "2026-12-08",
            "Birch Guesthouse",
            "INR 120.00 | Credit | Success",
            "Ref: ORIEL000138",
        ],
        {
            "kind": "history",
            "payments": [
                {"amount": "80.50", "currency": "INR", "status": "successful", "direction": "outgoing"},
                {"amount": "80.50", "currency": "INR", "status": "failed", "direction": "outgoing"},
                {"amount": "120.00", "currency": "INR", "status": "successful", "direction": "incoming"},
            ],
        },
    ),
    (
        "french-counter",
        "store",
        "Café du Passage",
        [
            "Facture CP-721",
            "Date: 08 décembre 2026",
            "Devise: EUR",
            "Sous-total: 17,10",
            "TVA 10%: 1,71",
            "Total TTC EUR 18,81",
        ],
        {"kind": "receipt", "total": "18.81", "currency": "EUR"},
    ),
)

CHALLENGES = (
    (
        "paytm-style",
        "wallet",
        "Paytm",
        [
            "Payment Details",
            "Paid to Cedar Books",
            "Amount: INR 250.00",
            "Payment status: Successful",
            "Date: 07 Dec 2026",
            "Paytm Transaction ID: PAYTM123098",
        ],
        {
            "kind": "payment",
            "payments": [
                {
                    "merchant": "Cedar Books",
                    "amount": "250.00",
                    "currency": "INR",
                    "date": "2026-12-07",
                    "status": "successful",
                    "direction": "outgoing",
                }
            ],
        },
    ),
    (
        "google-pay-style",
        "wallet",
        "Google Pay",
        [
            "Sent to Bramble Cafe successfully",
            "INR 310.00",
            "Dec 07, 2026",
            "UPI transaction ID: GOOGL123498",
            "Cashback offer",
            "INR 800.00",
        ],
        {
            "kind": "payment",
            "payments": [
                {
                    "merchant": "Bramble Cafe",
                    "amount": "310.00",
                    "currency": "INR",
                    "date": "2026-12-07",
                    "status": "successful",
                    "direction": "outgoing",
                }
            ],
        },
    ),
    (
        "bhim-style",
        "wallet",
        "BHIM",
        [
            "Money received from Harbor Studio successfully",
            "₹ 460.00",
            "Credited to Savings",
            "Date: 07 Dec 2026",
            "UPI Ref No: 142567890123",
        ],
        {
            "kind": "payment",
            "payments": [
                {
                    "merchant": "Harbor Studio",
                    "amount": "460.00",
                    "currency": "INR",
                    "date": "2026-12-07",
                    "status": "successful",
                    "direction": "incoming",
                }
            ],
        },
    ),
    (
        "tilted-small-receipt",
        "store",
        "Pine Counter",
        [
            "2026-12-05",
            "Purchase receipt",
            "Total: EUR 18.40",
        ],
        {
            "kind": "receipt",
            "merchant": "Pine Counter",
            "date": "2026-12-05",
            "total": "18.40",
            "currency": "EUR",
            "tax": None,
            "subtotal": None,
        },
    ),
    (
        "scanned-gst-invoice",
        "store",
        "Tax Invoice",
        [
            "Sold by: Bracken Supplies",
            "Bill date: 05 Dec 2026",
            "Taxable value: 500.00",
            "CGST 9%: 45.00",
            "SGST 9%: 45.00",
            "Invoice Total INR 590.00",
        ],
        {
            "kind": "invoice",
            "merchant": "Bracken Supplies",
            "date": "2026-12-05",
            "currency": "INR",
            "total": "590.00",
            "tax": None,
            "subtotal": "500.00",
            "effective_tax": "90.00",
            "tax_components": {"cgst": "45.00", "sgst": "45.00"},
        },
    ),
    (
        "handwritten-style",
        "store",
        "Birch Studio",
        [
            "Date: 07 December 2026",
            "Total: EUR 27.50",
        ],
        {
            "kind": "receipt",
            "merchant": "Birch Studio",
            "date": "2026-12-07",
            "total": "27.50",
            "currency": "EUR",
            "tax": None,
            "subtotal": None,
        },
    ),
)


def synthetic(layout, name, lines):
    size = (780, 1080) if layout == "history" else (820, 760) if layout == "wallet" else (1020, 740)
    image = Image.new("RGB", size, "#edf3fa" if layout != "store" else "#f6f6f6")
    draw = ImageDraw.Draw(image)
    font_root = Path("/usr/share/fonts/truetype/dejavu")
    body = ImageFont.truetype(font_root / "DejaVuSans.ttf", 25)
    title = ImageFont.truetype(font_root / "DejaVuSans-Bold.ttf", 36)
    draw.rounded_rectangle(
        (35, 35, size[0] - 35, size[1] - 35), radius=17, fill="white", outline="#d9e4ee", width=2
    )
    draw.text((67, 66), name, font=title, fill="#132b3c")
    draw.line((68, 126, size[0] - 68, 126), fill="#abc5e2", width=2)
    for index, line in enumerate(lines):
        left = 68 if layout != "wallet" else 84
        y = 158 + index * (68 if layout == "history" else 56)
        if index % 3 == 0 and layout != "store":
            draw.rounded_rectangle((left - 10, y - 7, size[0] - 74, y + 35), radius=7, fill="#e9f4ff")
        draw.text((left, y), line, fill="#17283a", font=body)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def challenge_image(case, data):
    if case not in ("scanned-gst-invoice", "handwritten-style", "tilted-small-receipt"):
        return data, "image/png"
    with Image.open(io.BytesIO(data)) as original:
        image = original.convert("RGB")
    if case == "tilted-small-receipt":
        image = image.resize((440, 319), Image.Resampling.LANCZOS).rotate(9, expand=True, fillcolor="#dfdfdf")
        shadow = Image.linear_gradient("L").resize(image.size).point(lambda x: 60 + x * 115 // 255)
        image = Image.composite(image, Image.new("RGB", image.size, "#484444"), shadow)
        image = image.filter(ImageFilter.GaussianBlur(0.55))
    if case == "handwritten-style":
        # Simulated uneven, slanted lettering. This sample does not measure real handwriting.
        image = image.transform(
            image.size,
            Image.Transform.AFFINE,
            (1, 0.15, -18, 0, 1, 0),
            Image.Resampling.BICUBIC,
            fillcolor="white",
        )
    output = io.BytesIO()
    format = "PDF" if case == "scanned-gst-invoice" else "JPEG"
    image.save(output, format, quality=55)
    return output.getvalue(), "application/pdf" if format == "PDF" else "image/jpeg"


def measure(config, private_labels=None):
    results = []
    inputs = [
        (case, *challenge_image(case, synthetic(layout, name, source)), expected, False)
        for case, layout, name, source, expected in (*CASES, *CHALLENGES)
    ]
    if private_labels:
        inputs += [
            (
                f"private-{index}",
                (private_labels.parent / item["path"]).read_bytes(),
                "image/jpeg",
                item["expected"],
                True,
            )
            for index, item in enumerate(json.loads(private_labels.read_text()), 1)
        ]
    for case, data, mime, expected, private in inputs:
        pages = prepare(data, mime)
        lines = evidence(config, pages, payment_image=mime != "application/pdf")
        extracted = local_extract(lines)
        fields = match_fields(extracted, lines, "ocr")
        metadata = supported_metadata(extracted, fields, lines)
        validation = finance(fields, metadata)
        kind = metadata["document_kind"]
        records = extract_document(
            SimpleNamespace(id=case, evidence=lines, fields=fields, result={"metadata": metadata}),
            SimpleNamespace(name=f"{case}.png"),
            kind,
        )
        predicted = {
            "kind": kind,
            **{key: field["value"] for key, field in fields.items()},
            "effective_tax": validation["tax_summary"]["effective"],
            "tax_components": {item["label"]: item["amount"] for item in metadata.get("tax_components", [])},
        }
        comparisons = [
            {"name": name, "expected": value, "actual": predicted[name]}
            for name, value in expected.items()
            if name != "payments"
        ]
        if "payments" in expected:
            comparisons.append(
                {"name": "payment_count", "expected": len(expected["payments"]), "actual": len(records)}
            )
            for index, definition in enumerate(expected["payments"]):
                row = records[index] if index < len(records) else {}
                comparisons.extend(
                    {"name": f"payment[{index}].{field}", "expected": value, "actual": row.get(field)}
                    for field, value in definition.items()
                )
        for comparison in comparisons:
            comparison["exact"] = comparison["expected"] == comparison["actual"]
            comparison["outcome"] = (
                "correct"
                if comparison["exact"]
                else "missing"
                if comparison["actual"] is None
                else "incorrect"
            )
            if private:
                comparison.pop("expected")
                comparison.pop("actual")
        results.append(
            {
                "case": case,
                "private_local": private,
                "flags": validation["flags"],
                "ocr_lines": len(lines),
                "payment_source_references": sum(
                    len(processed) for row in records for processed in row["evidence"].values()
                ),
                "comparisons": comparisons,
            }
        )
    return {
        "mode": "local_ocr",
        "inference_calls": 0,
        "documents": len(results),
        "exact": sum(value["exact"] for case in results for value in case["comparisons"]),
        "labels": sum(len(case["comparisons"]) for case in results),
        "cases": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--synthetic-only", action="store_true")
    mode.add_argument(
        "--private-labels",
        type=Path,
        help="Opt in to local images using a JSON list of path and expected fields",
    )
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    result = measure(Settings(_env_file=None), options.private_labels)
    data = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if options.output:
        options.output.write_text(data)
        print(
            f"{result['exact']}/{result['labels']} labeled checks across {result['documents']} documents, zero AI calls."
        )
    else:
        print(data, end="")
