from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from receiptor.config import Settings
from receiptor.db import TelegramNotification, TelegramPairing
from receiptor.main import create_app
from receiptor.telegram import TelegramTransport

PNG = Path(__file__).resolve().parents[3] / "fixtures/samples/clean_gst.png"
PDF = Path(__file__).resolve().parents[3] / "fixtures/samples/hotel_fr.pdf"
TOKEN = "555555:synthetic_bot_token_for_tests_only"
SECRET = "synthetic_webhook_test_secret"
VERIFICATION = {"X-Telegram-Bot-Api-Secret-Token": SECRET}


def workspace(client):
    result = client.post("/api/workspaces", json={}).json()
    path = f"/api/workspaces/{result['id']}"
    auth = {"Authorization": "Bearer " + result["token"]}
    return path, auth


def payload(update_id, *, user=1234, chat="private", **message):
    return {
        "update_id": update_id,
        "message": {"chat": {"type": chat, "id": user}, "from": {"id": user, "is_bot": False}, **message},
    }


def test_optional_telegram_unavailable_without_configuration(tmp_path):
    app = create_app(
        Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'off.sqlite'}"), start_worker=False
    )
    with TestClient(app) as client:
        path, auth = workspace(client)
        assert not client.get(f"{path}/telegram", headers=auth).json()["available"]
        assert client.post(f"{path}/telegram/pair", headers=auth).status_code == 503
        assert client.post("/api/telegram/webhook", headers=VERIFICATION, json=payload(1)).status_code == 404


def test_telegram_pairing_uploads_reports_and_revocation(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'local.sqlite'}",
        telegram_enabled=True,
        telegram_mode="webhook",
        telegram_bot_token=TOKEN,
        telegram_bot_username="ReceiptorTestBot",
        telegram_webhook_secret=SECRET,
    )
    app = create_app(settings, start_worker=False)
    replies = []
    files = []
    transient = True

    def remote(request):
        nonlocal transient
        path = request.url.path
        if "/file/" in path:
            return httpx.Response(
                200, content=PDF.read_bytes() if path.endswith(".pdf") else PNG.read_bytes()
            )
        if path.endswith("/getFile"):
            body = request.read()
            files.append(body)
            if b"retry-document" in body and transient:
                transient = False
                return httpx.Response(503)
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "file_path": "documents/sample.pdf" if b"document" in body else "photos/sample.jpg"
                    },
                },
            )
        replies.append((path.rsplit("/", 1)[-1], request.read()))
        return httpx.Response(200, json={"ok": True, "result": {}})

    transport = TelegramTransport(TOKEN, transport=httpx.MockTransport(remote))
    app.state.get_telegram_transport = lambda: transport
    with TestClient(app) as client:
        path, auth = workspace(client)
        _, unrelated = workspace(client)
        assert client.get(f"{path}/telegram", headers=unrelated).status_code == 404

        def code():
            response = client.post(f"{path}/telegram/pair", headers=auth)
            assert response.status_code == 200
            result = response.json()
            assert "receiptor_workspace" not in result["url"]
            return parse_qs(urlsplit(result["url"]).query)["start"][0]

        def hook(update, **msg):
            return client.post("/api/telegram/webhook", headers=VERIFICATION, json=payload(update, **msg))

        assert client.post("/api/telegram/webhook", json=payload(1)).status_code == 401
        first = code()
        with app.state.service.db.session(write=True) as db:
            db.query(TelegramPairing).one().expires = 1
        assert hook(1, text="/start " + first).status_code == 200
        second = code()
        assert hook(2, user=999, chat="group", text="/start " + second).status_code == 200
        assert not client.get(f"{path}/telegram", headers=auth).json()["connected"]
        assert hook(3, text="/start " + second).status_code == 200
        assert client.get(f"{path}/telegram", headers=auth).json()["connected"]
        hook(4, user=999, text="/start " + second)
        hook(
            5, user=999, document={"file_id": "stolen-document", "file_name": "private.pdf", "file_size": 100}
        )
        assert not files

        hook(6, document={"file_id": "oversize", "file_name": "huge.pdf", "file_size": 100_000_000})
        assert not files
        assert hook(7, photo=[{"file_id": "good-photo", "file_size": PNG.stat().st_size}]).status_code == 200
        assert hook(7, photo=[{"file_id": "good-photo", "file_size": PNG.stat().st_size}]).status_code == 200
        assert (
            hook(
                8,
                document={
                    "file_id": "retry-document",
                    "file_name": "hotel.pdf",
                    "file_size": PDF.stat().st_size,
                },
            ).status_code
            == 503
        )
        assert (
            hook(
                8,
                document={
                    "file_id": "retry-document",
                    "file_name": "hotel.pdf",
                    "file_size": PDF.stat().st_size,
                },
            ).status_code
            == 200
        )
        assert len(files) == 3
        rows = client.get(f"{path}/analytics", headers=auth).json()["rows"]
        assert len(rows) == 2
        assert all(row["job"]["state"] == "queued" for row in rows)
        hook(9, text="/status " + rows[0]["id"])
        assert b"Receipt queued" in replies[-1][1]
        hook(10, user=999, text="/report")
        assert replies[-1][0] == "sendMessage"
        hook(11, text="/report")
        assert replies[-1][0] == "sendDocument"
        assert b"receipt_id" in replies[-1][1]
        assert client.delete(f"{path}/telegram", headers=auth).json() == {"connected": False}
        hook(12, photo=[{"file_id": "revoked-photo", "file_size": PNG.stat().st_size}])
        assert len(files) == 3
    transport.http.close()


def test_polling_consumer_recovers_pairing_and_deduplicates_after_restart(tmp_path):
    import pytest

    from receiptor.telegram import TelegramCapture
    from receiptor.telegram_poll import run

    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'poll.sqlite'}",
        telegram_enabled=True,
        telegram_mode="polling",
        telegram_bot_token=TOKEN,
        telegram_bot_username="ReceiptorTestBot",
    )
    first_app = create_app(settings, start_worker=False)
    with TestClient(first_app) as client:
        path, auth = workspace(client)
        pairing = client.post(f"{path}/telegram/pair", headers=auth).json()
        code = parse_qs(urlsplit(pairing["url"]).query)["start"][0]
        assert client.post("/api/telegram/webhook", headers=VERIFICATION, json=payload(1)).status_code == 404

    class PollTransport:
        def __init__(self, batches):
            self.batches = iter(batches)
            self.offsets = []
            self.responses = []

        def call(self, method, data, **params):
            assert method == "getUpdates"
            self.offsets.append(data.get("offset"))
            try:
                return next(self.batches)
            except StopIteration:
                raise KeyboardInterrupt from None

        def deliver(self, reply):
            self.responses.append(reply.text)

        def file(self, identifier, cap):
            assert identifier == "poll-photo"
            assert PNG.stat().st_size < cap
            return PNG.read_bytes()

    pairing_update = payload(101, text="/start " + code)
    photo_update = payload(102, photo=[{"file_id": "poll-photo"}])
    first_transport = PollTransport([[pairing_update, photo_update]])
    with pytest.raises(KeyboardInterrupt):
        run(TelegramCapture(first_app.state.service, first_transport))
    assert first_transport.offsets == [None, 103]
    assert len(first_transport.responses) == 1  # Pairing response only.

    restarted = create_app(settings, start_worker=False)
    with TestClient(restarted) as client:
        transport = PollTransport([[photo_update]])
        with pytest.raises(KeyboardInterrupt):
            run(TelegramCapture(restarted.state.service, transport))
        assert transport.offsets == [None, 103]
        assert not transport.responses
        rows = client.get(f"{path}/analytics", headers=auth).json()["rows"]
        assert len(rows) == 1 and rows[0]["job"]["state"] == "queued"
        with restarted.state.service.db.session() as db:
            assert db.query(TelegramNotification).count() == 0


def test_committed_notification_events_for_web_and_telegram(tmp_path, monkeypatch):
    import io
    import json
    import runpy
    import time
    from uuid import uuid4

    from PIL import Image, ImageDraw, ImageFont

    from receiptor.db import Audit, Receipt
    from receiptor.documents import ocr_installed

    fixtures = PNG.parent
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'events.sqlite'}",
        telegram_enabled=True,
        telegram_mode="webhook",
        telegram_bot_token=TOKEN,
        telegram_bot_username="ReceiptorTestBot",
        telegram_webhook_secret=SECRET,
        frontend_origin="https://receiptor.example",
    )
    if not ocr_installed(settings):
        import pytest

        pytest.skip("Tesseract and its language packs are required for the synthetic receipt checks")
    app = create_app(settings, start_worker=False)
    messages = []
    jpg = io.BytesIO()
    with Image.open(PNG) as image:
        image.convert("RGB").save(jpg, format="JPEG", quality=50)
    telegram_photo = jpg.getvalue()

    def remote(request):
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "photos/sample.jpg"}})
        if "/file/" in request.url.path:
            return httpx.Response(200, content=telegram_photo)
        messages.append(json.loads(request.read()))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(messages)}})

    transport = TelegramTransport(TOKEN, transport=httpx.MockTransport(remote))
    app.state.get_telegram_transport = lambda: transport

    def synthetic(lines):
        image = Image.new("RGB", (900, 520), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
        for index, line in enumerate(lines):
            draw.text((45, 30 + index * 55), line, font=font, fill="black")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    with TestClient(app) as client:
        path, auth = workspace(client)
        _, stranger = workspace(client)
        code = parse_qs(urlsplit(client.post(f"{path}/telegram/pair", headers=auth).json()["url"]).query)[
            "start"
        ][0]
        webhook = "/api/telegram/webhook"
        assert (
            client.post(webhook, headers=VERIFICATION, json=payload(1, text="/start " + code)).status_code
            == 200
        )
        pref_path = f"{path}/telegram/notifications"
        assert client.patch(pref_path, headers=stranger, json={"enabled": False}).status_code == 404
        assert client.patch(pref_path, headers=auth, json={"started": True}).status_code == 200
        messages.clear()
        service = app.state.service

        def upload(name, content, key=None):
            headers = {**auth, **({"Idempotency-Key": key} if key else {})}
            response = client.post(
                f"{path}/documents", headers=headers, files=[("files", (name, content, "image/png"))]
            )
            assert response.status_code == 202, response.text
            return response.json()["files"][0]["receipt_id"]

        def process():
            claim = service.db.claim(service._notify_job_transition)
            assert claim
            service.process(*claim)

        def detail(receipt):
            return client.get(f"/api/receipts/{receipt}", headers=auth).json()

        unknown_category = synthetic(["Juniper Collective", "Date: 2026-12-05", "Grand Total INR 45.00"])
        receipt = upload("uncategorized.png", unknown_category, "web-repeat")
        assert upload("uncategorized.png", unknown_category, "web-repeat") == receipt
        process()
        row = detail(receipt)
        assert row["category"] is None and row["inclusion"] == "verified"
        assert row["tax_evidence"] == "unknown"
        automatic = [audit for audit in row["audit"] if audit["kind"] == "automatic_verification"]
        assert len(automatic) == 1
        assert automatic[0]["data"]["evidence"]["total"] == row["fields"]["total"]["evidence_ref"]
        with service.db.session(write=True) as db:
            legacy = db.get(Receipt, receipt)
            legacy.result = {**legacy.result, "flags": ["MISSING_CATEGORY"]}
            db.query(Audit).filter_by(receipt_id=receipt, kind="automatic_verification").delete()
        service.finalize_verifications()
        service.finalize_verifications()
        legacy_row = detail(receipt)
        assert legacy_row["inclusion"] == "verified"
        assert sum(event["kind"] == "automatic_verification" for event in legacy_row["audit"]) == 1
        assert (
            client.patch(
                f"/api/receipts/{receipt}",
                headers=auth,
                json={
                    "revision": row["revision"],
                    "changes": {"category": "office"},
                },
            ).status_code
            == 200
        )
        assert detail(receipt)["inclusion"] == "verified"

        mismatch = upload("mismatch.png", (fixtures / "mismatch.png").read_bytes())
        process()
        assert detail(mismatch)["inclusion"] == "provisional"
        assert "TOTAL_MISMATCH" in detail(mismatch)["flags"]
        missing = upload(
            "illegible-total.png",
            synthetic(["Cinder Studio", "Date: 2026-12-04", "Currency: INR", "Total: ???"]),
        )
        process()
        assert detail(missing)["inclusion"] == "unknown"

        photo = payload(2, photo=[{"file_id": "test-photo"}])
        for _ in range(2):
            assert client.post(webhook, headers=VERIFICATION, json=photo).status_code == 200
        process()
        snapshot = client.get(f"{path}/analytics", headers=auth).json()
        purchase = next(row for row in snapshot["rows"] if row["filename"] == "telegram-photo.jpg")
        assert purchase["inclusion"] == "verified"
        duplicate = upload("copy.jpg", telegram_photo)
        process()
        assert detail(duplicate)["inclusion"] == "excluded"

        evaluation = runpy.run_path(str(fixtures.parents[1] / "scripts/evaluate_document_layouts.py"))
        case = next(item for item in evaluation["CASES"] if item[0] == "minttransfer-credit-recreated")
        incoming = upload("mint-credit.png", evaluation["synthetic"](*case[1:4]))
        with monkeypatch.context() as patch:
            patch.setattr("receiptor.documents.reread_wallet_currency", lambda *_: 0)
            process()
        with service.db.session(write=True) as db:
            legacy = db.get(Receipt, incoming)
            legacy.result = {
                key: value for key, value in legacy.result.items() if key != "verification_policy"
            }
        assert detail(incoming)["payment_reread_available"]
        assert client.post(f"/api/receipts/{incoming}/retry", headers=stranger).status_code == 404
        assert client.post(f"/api/receipts/{incoming}/retry", headers=auth).status_code == 202
        process()
        row = detail(incoming)
        assert (row["currency"], row["total"], row["payment_evidence"], row["inclusion"]) == (
            "INR",
            "5000.00",
            "supported",
            "payment_held",
        )
        assert not row["needs_review"]
        assert not row["payment_reread_available"]
        assert client.post(f"/api/receipts/{incoming}/retry", headers=auth).status_code == 409
        assert any(event["kind"] == "automatic_verification" for event in row["audit"])
        reconciliation = client.get(f"{path}/reconciliation", headers=auth).json()
        record = next(item for item in reconciliation["payments"] if item["receipt_id"] == incoming)
        assert (record["direction"], record["status"], record["eligible"]) == (
            "incoming",
            "successful",
            False,
        )
        assert record["evidence"]["amount"] == record["evidence"]["currency"]
        assert (
            client.patch(
                f"/api/receipts/{incoming}",
                headers=auth,
                json={
                    "revision": row["revision"],
                    "changes": {"total": "5001.00"},
                },
            ).status_code
            == 200
        )
        corrected = client.get(f"{path}/reconciliation", headers=auth).json()["payments"][0]
        assert (
            corrected["amount"] == "5001.00" and corrected["reviewed_source_readings"]["amount"] == "5000.00"
        )

        upload("payment.png", (fixtures / "payment_success.png").read_bytes())
        process()
        view = client.get(f"{path}/reconciliation", headers=auth).json()
        debit = next(item for item in view["payments"] if item["direction"] == "outgoing")
        link = {
            "revision": view["revision"],
            "payment_id": debit["id"],
            "receipt_id": purchase["id"],
            "action": "link",
        }
        assert client.post(f"{path}/reconciliation", headers=auth, json=link).status_code == 200
        assert client.post(f"{path}/reconciliation", headers=auth, json=link).status_code == 409
        gst = upload(
            "marketplace-gst.png",
            synthetic(
                [
                    "Birch Collective",
                    "Tax Invoice",
                    "Order Confirmed",
                    "Date: 2026-12-06",
                    "Taxable value: 1000.00",
                    "CGST 9%: 90.00",
                    "SGST 9%: 90.00",
                    "Invoice Total Rs.1180.00",
                ]
            ),
        )
        process()
        assert detail(gst)["inclusion"] == "verified"
        assert detail(gst)["derived_tax"] == "180.00"
        refund = upload("refund.png", (fixtures / "refund.png").read_bytes())
        process()
        assert detail(refund)["inclusion"] == "verified"

        # A compressed wallet document remains held until an explicit financial decision.
        wallet_lines = [
            "Transaction Successful",
            "Paid to Alder Cafe",
            "Date: 2026-12-07",
            "Amount paid: INR 50.00",
            "UTR: 671248934599",
            "Cashback",
            "INR 900.00",
        ]
        wallet_image = synthetic(wallet_lines)
        from PIL import ImageOps

        with Image.open(io.BytesIO(wallet_image)) as image:
            buffer = io.BytesIO()
            ImageOps.invert(image).save(buffer, "JPEG", quality=55)
        wallet = upload("wallet.jpg", buffer.getvalue())
        process()
        wallet_row = detail(wallet)
        assert wallet_row["inclusion"] == "payment_held"
        assert wallet_row["classification"]["status"] == "successful"
        assert wallet_row["flags"] == ["PAYMENT_PURPOSE_REVIEW"]
        assert wallet_row["fields"]["total"]["value"] == "50.00"
        assert wallet_row["tax"] is None

        def classify(identifier, **changes):
            row = detail(identifier)
            values = {
                "total_kind": "paid",
                "direction": "outgoing",
                "status": "successful",
                "purpose": "merchant_expense",
                **changes,
            }
            response = client.patch(
                f"/api/receipts/{identifier}",
                headers=auth,
                json={"revision": row["revision"], "classification": values},
            )
            assert response.status_code == 200, response.text
            return response.json()["revision"]

        for conflict in ({"direction": "incoming"}, {"status": "pending"}, {"status": "failed"}):
            rejected = client.patch(
                f"/api/receipts/{wallet}",
                headers=auth,
                json={
                    "revision": wallet_row["revision"],
                    "classification": conflict,
                },
            )
            assert rejected.status_code == 422 and rejected.json()["code"] == "payment_source_conflict"
            assert detail(wallet)["inclusion"] == "payment_held"
        classify(wallet, purpose="personal_transfer")
        assert detail(wallet)["inclusion"] == "payment_held"
        corrected = client.patch(
            f"/api/receipts/{wallet}",
            headers=auth,
            json={
                "revision": detail(wallet)["revision"],
                "changes": {"category": "office", "tax": None},
            },
        )
        assert corrected.status_code == 200
        saved_revision = classify(wallet)
        assert detail(wallet)["inclusion"] == "verified"
        assert classify(wallet) == saved_revision
        reprocess = f"/api/receipts/{wallet}/reprocess"
        assert client.post(reprocess, headers=auth, json={"revision": saved_revision - 1}).status_code == 409
        assert client.post(reprocess, json={"revision": saved_revision}).status_code == 401
        assert client.post(reprocess, headers=auth, json={"revision": saved_revision}).status_code == 202
        assert client.post(reprocess, headers=auth, json={"revision": saved_revision}).status_code == 409
        assert detail(wallet)["inclusion"] == "verified"
        process()
        reprocessed = detail(wallet)
        assert reprocessed["inclusion"] == "verified"
        assert reprocessed["classification"]["purpose"] == "merchant_expense"
        assert reprocessed["fields"]["category"]["value"] == "office"
        assert reprocessed["fields"]["tax"]["value"] is reprocessed["fields"]["subtotal"]["value"] is None
        assert reprocessed["fields"]["tax"]["source_kind"] == "human"
        assert "reprocessed" in {event["kind"] for event in reprocessed["audit"]}
        assert client.get(f"/api/receipts/{wallet}/original", headers=auth).content == buffer.getvalue()
        with monkeypatch.context() as broken:

            def unavailable(*args):
                raise OSError("simulated source failure")

            broken.setattr(service, "_source", unavailable)
            assert (
                client.post(reprocess, headers=auth, json={"revision": reprocessed["revision"]}).status_code
                == 202
            )
            process()
        after_failure = detail(wallet)
        assert after_failure["inclusion"] == "verified"
        assert after_failure["job"]["state"] == "done"
        assert "reprocessing_failed" in {event["kind"] for event in after_failure["audit"]}

        repeat = upload("wallet-resaved.png", wallet_image)
        process()
        classify(repeat)
        assert detail(repeat)["inclusion"] == "excluded"
        invoice = upload(
            "matching-invoice.png",
            synthetic(
                ["Alder Cafe", "Tax Invoice", "Date: 2026-12-07", "Invoice Total INR 50.00"],
            ),
        )
        process()
        assert detail(invoice)["inclusion"] == "possible_duplicate"
        assert detail(invoice)["duplicates"][0]["receipt_id"] == wallet

        group_id = client.post(
            f"{path}/groups",
            headers=auth,
            json={
                "name": "Synthetic Group",
                "currency": "INR",
                "participants": ["A", "B"],
            },
        ).json()["id"]
        group = f"{path}/groups/{group_id}"
        a, b = [person["id"] for person in client.get(group, headers=auth).json()["participants"]]
        split = {
            "receipt_id": receipt,
            "amount": "40.00",
            "method": "equal",
            "revision": 0,
            "request_key": str(uuid4()),
            "shares": {a: "", b: ""},
            "paid": {a: "40.00"},
        }
        assert client.post(f"{group}/allocations", headers=auth, json=split).status_code == 200
        transfer = {
            "kind": "settlement",
            "amount": "20.00",
            "sender": b,
            "receiver": a,
            "date": "2026-12-07",
            "status": "confirmed",
            "revision": 1,
            "request_key": str(uuid4()),
        }
        assert client.post(f"{group}/transfers", headers=auth, json=transfer).status_code == 200
        assert client.post(f"{group}/transfers", headers=auth, json=transfer).json()["replayed"]
        contribution = {
            **transfer,
            "kind": "contribution",
            "sender": a,
            "receiver": None,
            "revision": 2,
            "request_key": str(uuid4()),
        }
        assert client.post(f"{group}/transfers", headers=auth, json=contribution).status_code == 200

        failed = upload("storage-failure.png", (fixtures / "hotel_fr.pdf").read_bytes())

        def cannot_read(*_):
            raise RuntimeError("synthetic processing failure")

        with monkeypatch.context() as patch:
            patch.setattr(service, "_source", cannot_read)
            process()
        assert detail(failed)["job"]["state"] == "retryable"

        now = int(time.time()) + 4
        while service.notifications.deliver(now):
            pass
        assert messages and all(message["chat_id"] == 1234 for message in messages)
        assert all(
            "https://receiptor.example/" in json.dumps(message["reply_markup"]) for message in messages
        )
        assert all(auth["Authorization"].split()[-1] not in json.dumps(message) for message in messages)
        body = "\n".join(message["text"] for message in messages)
        for label in (
            "EXPENSE VERIFIED",
            "Category: Uncategorized",
            "Total tax: Not established",
            "REVIEW REQUIRED",
            "DUPLICATE RECEIPT EXCLUDED",
            "INCOMING PAYMENT RECORDED",
            "PAYMENT RECONCILED",
            "REFUND RECEIVED",
            "SHARED EXPENSE ALLOCATED",
            "Individual shares",
            "Remaining group balance to settle: INR 0.00",
            "SETTLEMENT COMPLETED",
            "CONTRIBUTION RECORDED",
            "PROCESSING FAILED",
            "Retry processing",
        ):
            assert label in body, (label, body)
        for routine in (
            "Upload received",
            "Document processing started",
            "Processing completed",
            "Source extraction saved",
        ):
            assert routine not in body
        assert body.count("PAYMENT RECONCILED") == 1
        wallet_outcomes = [
            message
            for message in messages
            if wallet in json.dumps(message["reply_markup"]) and "EXPENSE VERIFIED" in message["text"]
        ]
        assert len(wallet_outcomes) == 1
        wallet_reviews = [
            message
            for message in messages
            if wallet in json.dumps(message["reply_markup"]) and "REVIEW REQUIRED" in message["text"]
        ]
        assert len(wallet_reviews) == 1
        assert "Payment purpose" in wallet_reviews[0]["text"]
        assert "User confirmed" in wallet_outcomes[0]["text"]
        assert "Tax: Not shown" in wallet_outcomes[0]["text"]
        assert body.count("SETTLEMENT COMPLETED") == 1
        for receipt_id in (receipt, purchase["id"], duplicate, gst, refund):
            outcome_messages = [
                message
                for message in messages
                if receipt_id in json.dumps(message["reply_markup"])
                and any(
                    title in message["text"]
                    for title in ("EXPENSE VERIFIED", "DUPLICATE RECEIPT EXCLUDED", "REFUND RECEIVED")
                )
            ]
            assert len(outcome_messages) == 1
            assert outcome_messages[0]["parse_mode"] == "HTML"
            assert len(outcome_messages[0]["reply_markup"]["inline_keyboard"]) == 2
        assert "CGST" in body and "SGST" in body

        compound = client.post(
            f"{path}/assistant/query",
            headers=auth,
            json={
                "question": "How much did I spend in total, which merchant contributed the most, and why was the incoming payment excluded? And what will I earn next year?"
            },
        ).json()
        assert compound["action"] == "compound"
        assert "INR 1775.00" in compound["answer"]
        assert "Birch Collective had the highest verified purchase spending" in compound["answer"]
        assert "incoming payment record" in compound["answer"] and "Could not answer" in compound["answer"]
        assert {receipt, purchase["id"], gst, refund, incoming} <= {
            cite["id"] for cite in compound["citations"]
        }
        assert client.get(f"{path}/analytics", headers=auth).json()["totals"]["verified"] == "1775.00"
        export = f"{path}/accounting-export"
        with_refund = client.post(export, headers=auth, json={}).json()
        purchases_only = client.post(export, headers=auth, json={"include_refunds": False}).json()
        assert with_refund["total"] == "1775.00" and with_refund["count"] == 5
        assert purchases_only["total"] == "2125.00" and purchases_only["count"] == 4

        for index, cmd in enumerate(
            ("/help", "/groups", "/balances", "/notifications", "/summary", "/pending"), 20
        ):
            assert (
                client.post(webhook, headers=VERIFICATION, json=payload(index, text=cmd)).status_code == 200
            )
        silent = upload("revoke-test.png", PNG.read_bytes())
        assert client.delete(f"{path}/telegram", headers=auth).status_code == 200
        before = len(messages)
        while service.notifications.deliver(now):
            pass
        assert len(messages) == before
        assert detail(silent)["job"]["state"] == "queued"
    transport.http.close()


def test_notification_restart_quiet_hours_and_rate_limit(tmp_path):
    import json
    import time
    from datetime import UTC, datetime

    from receiptor.db import TelegramBinding, TelegramPreference, Workspace
    from receiptor.notifications import (
        NotificationDelivery,
        enqueue_notification,
        next_summary,
        preferences_for,
    )
    from receiptor.providers import Route

    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'durable.sqlite'}",
        telegram_enabled=True,
        telegram_mode="webhook",
        telegram_bot_token=TOKEN,
        telegram_bot_username="ReceiptorTestBot",
        telegram_webhook_secret=SECRET,
        frontend_origin="https://receiptor.example",
        ai_workspace_call_cap=1,
        ai_global_daily_call_cap=2,
    )
    app = create_app(settings, start_worker=False)
    now = int(time.time())
    results = []
    mode = "rate"

    def remote(request):
        results.append(json.loads(request.read()))
        if mode == "rate":
            return httpx.Response(
                429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 35}}
            )
        if mode == "unknown":
            raise httpx.ReadTimeout("synthetic ambiguous failure")
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 123}})

    transport = TelegramTransport(TOKEN, transport=httpx.MockTransport(remote))
    with TestClient(app) as client:
        path, auth = workspace(client)
        workspace_id = path.rsplit("/", 1)[-1]
        db = app.state.service.db
        with db.session(write=True) as session:
            session.add(TelegramBinding(workspace_id=workspace_id, user_id=1234, chat_id=1234))
        with db.session(write=True) as session:
            for _ in range(2):
                enqueue_notification(
                    db, session, workspace_id, "retry:1", "financial", "Synthetic financial event"
                )
        delivery = NotificationDelivery(db, settings, transport)
        assert delivery.deliver(now + 4)
        assert not delivery.deliver(now + 14)
        with db.session() as session:
            event = session.get(TelegramNotification, (workspace_id, "retry:1"))
            assert (event.state, event.attempts, event.due_at) == ("queued", 1, now + 39)
        mode = "ok"
        restarted = create_app(settings, start_worker=False)
        delivery = NotificationDelivery(restarted.state.service.db, settings, transport)
        assert delivery.deliver(now + 40)
        assert not delivery.deliver(now + 41)
        with db.session() as session:
            event = session.get(TelegramNotification, (workspace_id, "retry:1"))
            assert (event.state, event.attempts, event.payload) == ("sent", 2, {})
        assert len(results) == 2

        with db.session(write=True) as session:
            enqueue_notification(db, session, workspace_id, "unknown:1", "financial", "Outcome uncertain")
        mode = "unknown"
        assert delivery.deliver(now + 45)
        assert not delivery.deliver(now + 1000)
        with db.session() as session:
            assert session.get(TelegramNotification, (workspace_id, "unknown:1")).state == "uncertain"

        with db.session(write=True) as session:
            enqueue_notification(db, session, workspace_id, "lost-claim:1", "financial", "Sender stopped")
        assert delivery.claim(now + 50)
        assert not NotificationDelivery(db, settings, transport).deliver(now + 100)
        with db.session() as session:
            assert session.get(TelegramNotification, (workspace_id, "lost-claim:1")).state == "uncertain"

        route = Route("gemini", "gemini-3.1-flash-lite", "synthetic-test-key", True)
        pool = app.state.service.providers
        assert pool._reserve(workspace_id, None, route, "assistant")
        assert not pool._reserve(workspace_id, None, route, "assistant")
        assert not pool._reserve(workspace_id, None, route, "assistant")
        stranger_path, _ = workspace(client)
        assert pool._reserve(stranger_path.rsplit("/", 1)[-1], None, route, "assistant")
        assert not pool._reserve(workspace_id, None, route, "assistant")
        with db.session() as session:
            usage = session.query(TelegramNotification).filter_by(channel="usage").all()
            assert len(usage) == 2
            assert {"workspace", "global"} == {event.event_id.rsplit(":", 1)[-1] for event in usage}
            budget = pool.budget_status(session, session.get(Workspace, workspace_id), datetime.now(UTC))
            assert budget["used"] == 1 and budget["cap"] == 1
            assert budget["service_limit_reached"]
            assert budget["reset_at"].endswith("T00:00:00+00:00")
            assert all("00:00 UTC" in event.payload["text"] for event in usage)

        pref_path = f"{path}/telegram/notifications"
        assert client.patch(pref_path, headers=auth, json={"quiet_start": "22:00"}).status_code == 422
        assert (
            client.patch(
                pref_path,
                headers=auth,
                json={
                    "quiet_start": "22:00",
                    "quiet_end": "07:00",
                    "summary": "daily",
                    "timezone": "Asia/Kolkata",
                },
            ).status_code
            == 200
        )
        floor = datetime.fromtimestamp(now, UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        tonight = int(floor.timestamp()) + 19 * 3600  # 00:30 in Asia/Kolkata.
        if tonight <= now + 60:
            tonight += 86400
        mode = "ok"
        with db.session(write=True) as session:
            scheduled = session.get(TelegramPreference, workspace_id)
            scheduled.next_summary = tonight - 1
            assert next_summary(preferences_for(session, workspace_id), tonight) == tonight + 8 * 3600 + 1800
        before = len(results)
        delivery.schedule(tonight)
        delivery.schedule(tonight)
        while delivery.deliver(tonight + 5):
            pass
        assert len(results) == before
        with db.session() as session:
            summary = session.query(TelegramNotification).filter_by(channel="summary").one()
            assert summary.state == "queued"
            assert summary.due_at == tonight + 6 * 3600 + 1800
        assert client.patch(pref_path, headers=auth, json={"enabled": False}).status_code == 200
        while delivery.deliver(tonight + 6 * 3600 + 1801):
            pass
        assert len(results) == before
    transport.http.close()
