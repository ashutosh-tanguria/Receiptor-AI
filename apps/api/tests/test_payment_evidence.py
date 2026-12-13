import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from receiptor import pipeline
from receiptor.config import Settings
from receiptor.documents import evidence, ocr_installed, prepare
from receiptor.evidence import local_extract, match_fields
from receiptor.finance import finance, supported_metadata
from receiptor.payments import extract_record
from receiptor.schema import Claim, Extraction

FULL_PAYMENT = [
    "Transaction Successful",
    "Date: 07 Dec 2026",
    "Paid to Alder Books INR 240",
    "Debited from Example Bank Rs. 240",
    "Offers",
    "INR 10,000",
]


def source(*texts):
    return [
        {
            "text": text,
            "box": [20, 20 + index * 24, 160, 21],
            "score": 94,
            "kind": "ocr",
            "page": 1,
            "id": str(index),
        }
        for index, text in enumerate(texts)
    ]


def evaluate(lines):
    extracted = local_extract(lines)
    fields = match_fields(extracted, lines, "ocr")
    metadata = supported_metadata(extracted, fields, lines)
    return fields, metadata, finance(fields, metadata)


def payment_image(dark=False, compressed=False):
    """Fictional payment screenshot for real OCR, with separate amount and counterparty columns."""
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    foreground = "#f6f7fa" if dark else "#17283b"
    background = "#1c1b22" if dark else "#f8f9fc"
    image = Image.new("RGB", (720, 1500), background)
    canvas = ImageDraw.Draw(image)
    for title, x, y, size in (
        ("Transaction Successful", 120, 110, 34),
        ("10:03 am on 07 Dec 2026", 120, 158, 26),
        ("Paid to", 45, 256, 28),
        ("Alder Books", 130, 335, 32),
        ("₹240", 588, 335, 32),
        ("Payment Details", 55, 475, 31),
        ("UPI Transaction ID: SYNTH20261207", 55, 546, 25),
        ("Debited from", 45, 644, 28),
        ("Example Bank", 130, 709, 28),
        ("₹240", 588, 706, 32),
        ("Rewards", 45, 1100, 28),
        ("₹10,000", 45, 1150, 32),
    ):
        canvas.text((x, y), title, font=ImageFont.truetype(font_path, size), fill=foreground)
    if compressed:
        image = image.resize((396, 825), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=42 if compressed else 85)
    return out.getvalue()


@pytest.mark.parametrize(("dark", "compressed"), [(False, False), (True, False), (True, True)])
def test_payment_screenshot_ocr(dark, compressed):
    settings = Settings(_env_file=None)
    if not ocr_installed(settings):
        pytest.skip("Tesseract is required for the payment image fixtures")
    pages = prepare(payment_image(dark, compressed), "image/jpeg")
    lines = evidence(settings, pages)
    fields, metadata, result = evaluate(lines)
    payment = extract_record(lines, "test", "synthetic.jpg", history=False)
    assert fields["merchant"]["value"] == "Alder Books"
    assert payment["amount"] == "240.00"
    assert metadata["total_kind"] == "paid"
    assert payment["currency"] == "INR"
    assert payment["date"] == "2026-12-07"
    assert (payment["direction"], payment["status"]) == ("outgoing", "successful")
    assert len(payment["evidence"]["amount"]) == 2
    assert fields["tax"]["value"] is fields["subtotal"]["value"] is None
    assert result["arithmetic"] == "not_applicable"
    assert result["flags"] == ["PAYMENT_PURPOSE_REVIEW"]
    for name in ("merchant", "total", "currency", "date"):
        assert fields[name]["status"] == "supported"
        line = next(line for line in lines if line["id"] == fields[name]["evidence_ref"])
        x, y, w, h = line["box"]
        assert x >= 0 and y >= 0 and x + w <= pages[0].width and y + h <= pages[0].height


@pytest.mark.parametrize(
    ("header", "party", "amount", "direction", "status"),
    [
        ("Paytm", "Paid to Alder Books", "Rs 240", "outgoing", "successful"),
        ("Google Pay", "Sent to Alder Books", "INR 240", "outgoing", "successful"),
        ("BHIM", "Received from Alder Books", "₹240", "incoming", "successful"),
        ("Example Bank", "Debited from Sample Account", "Amount paid: Rs. 240", "outgoing", "pending"),
        ("Example Bank", "Sent to Alder Books", "Amount paid: INR 240", "outgoing", "failed"),
    ],
)
def test_payment_context_statuses(header, party, amount, direction, status):
    lines = source(
        header,
        f"Payment {status.title()}",
        party,
        amount,
        "Date: 07 Dec 2026",
        "Rewards available",
        "₹10,000",
    )
    record = extract_record(lines, "case", "synthetic", history=False)
    assert (record["amount"], record["currency"], record["direction"], record["status"]) == (
        "240.00",
        "INR",
        direction,
        status,
    )
    fields, metadata, result = evaluate(lines)
    assert ("PAYMENT_PURPOSE_REVIEW" in result["flags"]) == (
        direction == "outgoing" and status == "successful"
    )
    if header != "Example Bank":
        assert fields["merchant"]["value"] == "Alder Books"
    metadata["payment_review"] = {"purpose": "personal_transfer"}
    assert "PAYMENT_PURPOSE_REVIEW" not in finance(fields, metadata)["flags"]


def test_different_amounts_and_unconfirmed_candidates():
    fields, _, result = evaluate(source(*FULL_PAYMENT[:3], "Debited from Example Bank Rs. 245"))
    assert fields["total"]["value"] is None
    assert set(fields["total"]["alternatives"]) == {"240", "245"}
    assert "CONFLICT_TOTAL" in result["flags"]
    lines = source(
        "Payment Successful", "Paid to", "alder@upi", "Date: 07 Dec 2026", "Transaction ID: SYNTH00000000"
    )
    guessed = Extraction(
        document_kind="payment", merchant=Claim(value="Alder Books"), total=Claim(value="240")
    )
    fields = match_fields(guessed, lines, "model")
    assert fields["merchant"]["value"] is fields["total"]["value"] is None
    assert fields["merchant"]["alternatives"] == fields["merchant"]["ai_candidates"] == ["Alder Books"]


def test_recognizable_payment_provider_sees_only_filtered_claims(monkeypatch):
    issued = []
    lines = source(*FULL_PAYMENT, "alder-test@upi", "UTR: 123456789123", "Contact 3216549870")
    calls = []

    class Pool:
        def routes(self):
            return [True]

        def generate(self, workspace, receipt, schema, prompt, pages, evidence_lines, purpose):
            assert pages == []
            calls.append((evidence_lines, purpose))
            return Extraction(document_kind="payment", total=Claim(value="240")), None

    monkeypatch.setattr(pipeline, "prepare", lambda *_: [object()])
    monkeypatch.setattr(pipeline, "evidence", lambda *_, **__: issued)
    graph = pipeline.build_graph(Settings(_env_file=None), Pool(), lambda _: None, lambda _: None)
    state = {"mime": "image/jpeg", "workspace": "test", "receipt": "test"}
    issued[:] = lines
    assert graph.invoke(state, context=pipeline.DocumentRuntime(b""))["source"] == "ocr"
    assert not calls
    issued[:] = [line for line in lines if not line["text"].startswith("Date")]
    result = graph.invoke(state, context=pipeline.DocumentRuntime(b""))
    assert result["fields"]["date"]["value"] is None
    assert calls == [
        (
            [
                {"page": 1, "text": f"{label}: {value}"}
                for label, value in (("merchant", "Alder Books"), ("total", "240"), ("currency", "INR"))
            ],
            "extract",
        )
    ]
