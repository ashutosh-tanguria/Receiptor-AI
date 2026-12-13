import csv
import io
import json
from decimal import Decimal
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient

from receiptor import fx
from receiptor.config import Settings
from receiptor.db import Database
from receiptor.documents import evidence, ocr_installed, prepare
from receiptor.evidence import local_extract, match_fields
from receiptor.main import create_app

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "samples"


def test_invalid_database_uri_error_omits_credentials():
    with pytest.raises(ValueError, match="DATABASE_URL must be a complete") as error:
        Database(Settings(_env_file=None, database_url="postgresql://postgres:synthetic-secret"))
    assert "synthetic-secret" not in str(error.value)
    assert error.value.__suppress_context__


@pytest.fixture
def harness(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'work.sqlite'}",
        _env_file=None,
        ai_free_tier_confirmed=False,
        public_mode=False,
    )
    app = create_app(settings, start_worker=False)
    with TestClient(app) as client:
        yield client, app.state.service


def new(client, **body):
    response = client.post("/api/workspaces", json=body)
    assert response.status_code == 201, response.text
    workspace = response.json()
    return workspace["id"], {"Authorization": f"Bearer {workspace['token']}"}


def upload(client, ws, headers, *files):
    return client.post(
        f"/api/workspaces/{ws}/documents", headers=headers, files=[("files", file) for file in files]
    )


def local_lines(filename, settings):
    if not ocr_installed(settings):
        pytest.skip("Tesseract and language packs required for a real OCR check")
    path = FIXTURES / filename
    return evidence(
        settings, prepare(path.read_bytes(), "application/pdf" if path.suffix == ".pdf" else "image/png")
    )


def process_next(service):
    claimed = service.db.claim()
    assert claimed
    service.process(*claimed)


def test_live_local_ocr_pdf_evidence():
    settings = Settings(_env_file=None)
    fixtures = {
        "clean_gst.png": ("850.00", "INR", "2026-12-01", "40.48"),
        "hotel_fr.pdf": ("120.00", "EUR", "2026-11-30", "10.00"),
        "receipt_jp.png": ("3000", "JPY", "2026-11-30", None),
        "scan_pdf.pdf": ("700.00", "INR", "2026-12-04", None),
        "cropped_total.png": (None, "INR", "2026-12-01", "40.48"),
        "ambiguous.png": ("16.00", None, None, None),
        "untrusted_text.png": ("100.00", "INR", "2026-12-03", None),
    }
    for fixture, expected in fixtures.items():
        lines = local_lines(fixture, settings)
        extracted = local_extract(lines)
        fields = match_fields(extracted, lines, "ocr")
        values = tuple(fields[name]["value"] for name in ("total", "currency", "date", "tax"))
        assert values == expected, (fixture, fields)
        if fields["total"]["value"]:
            source = next(line for line in lines if line["id"] == fields["total"]["evidence_ref"])
            assert source["page"] >= 1 and (source["box"] or source["kind"] == "pdf_text")


def test_batch_to_csv_retry_restart_and_workspace_isolation(harness):
    client, service = harness
    if not ocr_installed(service.settings):
        pytest.skip("Tesseract and language packs required")
    workspace, access = new(client)
    stranger, stranger_access = new(client)
    clean = (FIXTURES / "clean_gst.png").read_bytes()
    batch = upload(
        client,
        workspace,
        access,
        ("clean.png", clean, "image/png"),
        ("bad.png", b"spoofed", "image/png"),
        ("duplicate.png", clean, "image/png"),
    )
    assert batch.status_code == 202, batch.text
    first, invalid, second = batch.json()["files"]
    receipt = f"/api/receipts/{first['receipt_id']}"
    assert "error" in invalid
    assert client.get(receipt, headers=stranger_access).status_code == 404
    assert client.get(f"{receipt}/preview/1", headers=stranger_access).status_code == 404
    assert client.get(f"{receipt}/original", headers=stranger_access).status_code == 404
    assert client.post(f"{receipt}/retry", headers=stranger_access).status_code == 404
    assert client.get(f"/api/jobs/{first['job_id']}", headers=stranger_access).status_code == 404
    assert client.get(f"/api/workspaces/{workspace}/export", headers=stranger_access).status_code == 404
    assert (
        client.get(f"/api/workspaces/{workspace}/export?format=pdf", headers=stranger_access).status_code
        == 404
    )
    assert client.get("/api/proofs/verified").status_code == 401
    process_next(service)
    process_next(service)
    with TestClient(create_app(service.settings, start_worker=False)) as restarted:
        assert restarted.get(f"{receipt}/preview/1", headers=access).headers["content-type"] == "image/jpeg"
        original = restarted.get(f"{receipt}/original", headers=access)
        assert original.status_code == 200 and original.content == clean
        assert original.headers["content-disposition"] == "attachment; filename*=UTF-8''clean.png"
        summary = restarted.get(f"/api/workspaces/{workspace}/analytics", headers=access).json()
        assert summary["totals"]["verified"] == "850.00"
        assert summary["counts"]["excluded"] == 1
        assert (
            restarted.get(f"/api/workspaces/{stranger}/analytics", headers=stranger_access).json()["rows"]
            == []
        )
        assert restarted.get(receipt, headers=access).json()["result"]["arithmetic"] == "pass"
        assert (
            restarted.get(f"/api/receipts/{second['receipt_id']}", headers=access).json()["inclusion"]
            == "excluded"
        )

    detail = client.get(receipt, headers=access).json()
    patch = {"revision": detail["revision"], "changes": {"category": "office"}}
    assert client.patch(receipt, headers=access, json=patch).status_code == 200
    assert client.patch(receipt, headers=access, json=patch).status_code == 409
    summary = client.get(f"/api/workspaces/{workspace}/analytics", headers=access).json()
    proof = client.get("/api/proofs/verified", headers=access).json()
    export = client.get(f"/api/workspaces/{workspace}/export", headers=access)
    rows = list(csv.DictReader(io.StringIO(export.text)))
    assert rows[0]["category"] == "office"
    assert rows[0]["arithmetic_check"] == "pass" and rows[0]["fx_source"] == "identity"
    assert rows[0]["fx_requested_date"] == "2026-12-01"
    assert rows[1]["duplicate_sources"] == first["receipt_id"]
    assert sum(Decimal(row["verified_contribution"] or 0) for row in rows) == 850
    assert export.headers["x-receipt-fingerprint"] == proof["fingerprint"] == summary["fingerprint"]
    assert [r["id"] for r in proof["included"]] == [first["receipt_id"]]
    query = client.post(
        f"/api/workspaces/{workspace}/assistant/query",
        headers=access,
        json={"question": "How much did I spend on office?"},
    ).json()
    assert query["facts"]["amount"] == "850.00" and query["citations"][0]["id"] == first["receipt_id"]
    assert client.delete(f"/api/workspaces/{workspace}", headers=access).status_code == 202
    assert client.get(receipt, headers=access).status_code == 401
    service.cleanup()


def test_readiness_rejects_public_storage_without_exposing_the_key(tmp_path, monkeypatch):
    import httpx

    flags = [True, False]
    requests = []

    def get(url, **kwargs):
        requests.append(url)
        assert kwargs["headers"] == {"apikey": "sb_secret_fixture"}
        return httpx.Response(
            200, request=httpx.Request("GET", url), json={"id": "receipts", "public": flags.pop(0)}
        )

    monkeypatch.setattr(httpx, "get", get)
    revision = "aabbccdd" * 5
    monkeypatch.setenv("RENDER_GIT_COMMIT", revision)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'ready.sqlite'}",
        supabase_url="https://fixture.supabase.co/rest/v1",
        supabase_service_role_key="sb_secret_fixture",
    )
    with TestClient(create_app(settings, start_worker=False)) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/ready")
        assert response.status_code == 503 and response.json()["code"] == "storage_unavailable"
        assert "sb_secret_fixture" not in response.text
        readiness = client.get("/ready").json()
        assert readiness["storage"] == "private_bucket"
        assert readiness["revision"] == revision
        assert client.get("/ready").status_code == 200
    assert requests == ["https://fixture.supabase.co/storage/v1/bucket/receipts"] * 2


def test_private_storage_original_round_trip_and_deletion_with_http_double(tmp_path, monkeypatch):
    import httpx

    from receiptor.storage import PrivateStorage

    config = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'storage.sqlite'}",
        supabase_url="https://fixture.supabase.co",
        supabase_service_role_key="fixture-role",
    )
    app = create_app(config, start_worker=False)
    service = app.state.service
    objects = {}
    real_client = httpx.Client

    def storage_request(request):
        assert request.headers["apikey"] == "fixture-role"
        assert request.headers["Authorization"] == "Bearer fixture-role"
        if request.method == "POST":
            key = request.url.path.removeprefix("/storage/v1/object/receipts/")
            objects[key] = request.content
            return httpx.Response(200)
        if request.method == "GET":
            key = request.url.path.removeprefix("/storage/v1/object/authenticated/receipts/")
            return httpx.Response(200, content=objects[key])
        assert request.method == "DELETE" and request.url.path == "/storage/v1/object/receipts"
        for key in json.loads(request.content)["prefixes"]:
            objects.pop(key)
        return httpx.Response(200)

    transport = httpx.MockTransport(storage_request)
    monkeypatch.setattr(PrivateStorage, "assert_private", lambda self: None)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs))
    with TestClient(app) as client:
        owner, auth = new(client)
        stranger, stranger_auth = new(client)
        raw = (FIXTURES / "clean_gst.png").read_bytes()
        queued = upload(client, owner, auth, ("remote.png", raw, "image/png")).json()["files"][0]
        path = f"/api/receipts/{queued['receipt_id']}/original"
        assert client.get(path, headers=auth).content == raw and not objects
        process_next(service)
        assert objects == {f"{owner}/{queued['document_id']}": raw}
        assert client.get(path, headers=stranger_auth).status_code == 404
        assert client.get(path, headers=auth).content == raw
        assert client.delete(f"/api/workspaces/{owner}", headers=auth).status_code == 202
        assert client.get(path, headers=auth).status_code == 401
        service.cleanup()
        assert not objects
        assert client.delete(f"/api/workspaces/{stranger}", headers=stranger_auth).status_code == 202


def test_payment_confirmation_and_history_do_not_enter_receipt_totals(harness):
    client, service = harness
    workspace, auth = new(client)
    names = ("clean_gst.png", "payment_success.png", "payment_history.png")
    batch = upload(
        client, workspace, auth, *((name, (FIXTURES / name).read_bytes(), "image/png") for name in names)
    )
    assert batch.status_code == 202
    for _ in names:
        process_next(service)
    summary = client.get(f"/api/workspaces/{workspace}/analytics", headers=auth).json()
    assert summary["totals"]["verified"] == "850.00"
    assert summary["counts"]["payment_held"] == 2
    for item, kind in zip(batch.json()["files"][1:], ("payment", "history"), strict=True):
        receipt = client.get(f"/api/receipts/{item['receipt_id']}", headers=auth).json()
        assert receipt["result"]["metadata"]["document_kind"] == kind
        assert receipt["inclusion"] == "payment_held"


def test_durable_attempts_fence_old_worker(harness):
    from receiptor.db import Job

    client, service = harness
    workspace, auth = new(client)
    png = (FIXTURES / "clean_gst.png").read_bytes()
    queued = upload(client, workspace, auth, ("clean.png", png, "image/png")).json()["files"][0]
    job, token = service.db.claim()
    assert job == queued["job_id"]
    with service.db.session(write=True) as session:
        session.get(Job, job).lease = 0
    next_job, next_token = service.db.claim()
    assert job == next_job and token != next_token
    assert service.db.claim() is None
    with service.db.session() as session:
        assert service.db.active_job(session, job, token) is None
        assert service.db.active_job(session, job, next_token) is not None


def test_fx_validation_and_identity():
    from decimal import Decimal

    body = {"base": "USD", "quote": "INR", "date": "2025-06-13", "rate": Decimal("85.92")}
    validated = fx.validate_rate(body, "USD", "INR", "2025-06-14", 7)
    assert validated["observed_date"] == "2025-06-13"
    assert fx.convert("25.00", validated) == "2148.00"
    for invalid in (
        {"date": "2025-06-15"},
        {"date": "2025-06-06"},
        {"quote": "USD"},
        {"rate": "0"},
        {"rate": "NaN"},
        {"rate": "Infinity"},
    ):
        with pytest.raises(ValueError):
            fx.validate_rate({**body, **invalid}, "USD", "INR", "2025-06-14", 7)
    assert fx.convert("25", fx.identity("JPY", "2025-06-14")) == "25"


def test_historical_retry_is_bounded_and_survives_database_restart(harness, monkeypatch):
    import httpx

    from receiptor.db import Database, FXAttempt

    _, service = harness
    requested = "2025-06-13"
    pair = ("USD", "INR", requested)
    cache_key = fx.fx_key(*pair)
    calls = []

    def temporary(_url, **kwargs):
        calls.append(kwargs["params"]["date"])
        raise httpx.ReadTimeout("synthetic FX outage")

    monkeypatch.setattr(httpx, "get", temporary)
    assert fx.resolve_fx(service.db, *pair, 7) is None
    reopened = Database(service.settings)
    assert fx.resolve_fx(reopened, *pair, 7) is None
    assert calls == [requested]

    for _ in range(3):
        with reopened.session(write=True) as session:
            session.get(FXAttempt, cache_key).next_at = 0
        assert fx.resolve_fx(reopened, *pair, 7) is None
    assert calls == [requested] * 3


def test_tax_correction_refunds_filters_and_reporting_share_snapshot(harness, monkeypatch):
    from PIL import Image, ImageDraw, ImageFont

    from receiptor.db import FXRow

    client, service = harness
    workspace, access = new(client, reporting_currency="USD")
    api = f"/api/workspaces/{workspace}"
    fx_requests = []

    def historical_rate(url, **kwargs):
        import httpx

        assert url.endswith("/INR/USD")
        requested = kwargs["params"]["date"]
        fx_requests.append(requested)
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"base": "INR", "quote": "USD", "date": "2026-12-04", "rate": "0.012345"},
        )

    monkeypatch.setattr(fx.httpx, "get", historical_rate)

    def png(*lines):
        image = Image.new("RGB", (1000, 620), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=40)
        for index, line in enumerate(lines):
            draw.text((45, 38 + index * 66), line, fill="black", font=font)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    cafe = png(
        "Pine Cafe",
        "Date: 2026-12-05",
        "Subtotal: INR 1000.00",
        "CGST 9% INR 90.00",
        "SGST 9% INR 90.00",
        "Grand total INR 1180.00",
        "Tax exclusive",
    )
    refund = png(
        "Pine Cafe", "Credit Note 5204", "Date: 2026-12-04", "Grand total INR -180.00", "GST 18% 20.00"
    )
    response = upload(
        client,
        workspace,
        access,
        ("purchase.png", cafe, "image/png"),
        ("refund.png", refund, "image/png"),
        ("duplicate.png", cafe, "image/png"),
    )
    assert response.status_code == 202
    for _ in range(3):
        process_next(service)
    # Exercise the same bounded historical FX catch-up used by the background worker.
    service.catch_up_fx()
    assert set(fx_requests) == {"2026-12-04", "2026-12-05"}

    raw = client.get(api + "/analytics", headers=access).json()
    assert raw["counts"]["excluded"] == 1 and raw["counts"]["verified"] == 2
    assert raw["totals"] == {"verified": "12.35", "provisional": "0.00", "refunds": "-2.22"}
    assert raw["dashboard"]["categories"][0]["amount"] == "14.57"
    assert raw["dashboard"]["tax"]["known"]["amount"] == "1.97"
    before = raw["fingerprint"]

    receipt = f"/api/receipts/{response.json()['files'][0]['receipt_id']}"
    detail = client.get(receipt, headers=access).json()
    tax = detail["result"]["tax_summary"]
    component = tax["components"][0]
    patch = {
        "revision": detail["revision"],
        "changes": {"total": "1190.00"},
        "tax_components": {component["id"]: {"amount": "100.00", "rate": "10"}},
    }
    assert client.patch(receipt, headers=access, json=patch).status_code == 200
    assert client.patch(receipt, headers=access, json=patch).status_code == 409
    detail = client.get(receipt, headers=access).json()
    tax = detail["result"]["tax_summary"]
    assert (tax["derived"], tax["status"], detail["result"]["arithmetic"]) == ("190.00", "confirmed", "pass")
    assert tax["components"][0]["evidence_ref"] is None
    assert tax["components"][0]["original_evidence_ref"] == component["evidence_ref"]
    change = detail["audit"][-1]["data"][f"tax_component:{component['id']}"]
    assert change["before"]["amount"] == "90.00" and change["after"]["amount"] == "100.00"

    settings = client.get(api, headers=access).json()
    preference = {key: settings[key] for key in ("revision", "name", "reporting_currency", "demo")}
    assert (
        client.patch(api, headers=access, json={**preference, "period_start": "2026-12-05"}).status_code
        == 200
    )
    raw = client.get(api + "/analytics", headers=access).json()
    assert raw["fingerprint"] != before
    assert raw["counts"]["outside_period"] == 1
    assert raw["totals"]["verified"] == raw["dashboard"]["categories"][0]["amount"] == "14.69"
    assert raw["dashboard"]["tax"]["known"]["amount"] == "2.35"
    assert raw["dashboard"]["tax"]["covered"] == raw["dashboard"]["tax"]["eligible"] == 1
    csv_rows = list(csv.DictReader(io.StringIO(client.get(api + "/export", headers=access).text)))
    assert {row["fingerprint"] for row in csv_rows} == {raw["fingerprint"]}
    assert sum(
        Decimal(row["verified_contribution"]) for row in csv_rows if row["verified_contribution"]
    ) == Decimal("14.69")
    assert sum(
        Decimal(row["verified_tax_contribution"]) for row in csv_rows if row["verified_tax_contribution"]
    ) == Decimal("2.35")
    assert sum(map(Decimal, json.loads(csv_rows[0]["verified_tax_breakdown"]).values())) == Decimal("2.35")
    report = client.get(api + "/export?format=pdf", headers=access)
    assert report.status_code == 200, report.text[:100]
    assert report.headers["x-receipt-fingerprint"] == raw["fingerprint"]
    assert report.headers["content-type"] == "application/pdf"
    with pdfium.PdfDocument(report.content) as document:
        text = " ".join(" ".join(page.get_textpage().get_text_bounded().split()) for page in document)
    for expected in ("USD 14.69", "USD 2.35", raw["fingerprint"], "2026-12-05", detail["id"], "Frankfurter"):
        assert expected in text
    month = raw["dashboard"]["tax"]["months"][0]
    assert month["parts"]["cgst"]["contributions"] == {detail["id"]: "1.24"}

    twin = png(
        "Pine Cafe",
        "Date: 2026-12-05",
        "Subtotal INR 1000.00",
        "CGST 10% INR 100.00",
        "SGST 9% INR 90.00",
        "Grand total INR 1190.00",
        "Tax exclusive",
        "Customer copy",
    )
    added = upload(client, workspace, access, ("similar.png", twin, "image/png"))
    assert added.status_code == 202
    process_next(service)
    twin_url = f"/api/receipts/{added.json()['files'][0]['receipt_id']}"
    candidate = client.get(twin_url, headers=access).json()
    assert candidate["inclusion"] == "possible_duplicate"
    decision = {"revision": candidate["revision"], "candidate_id": detail["id"], "action": "keep_both"}
    decided = client.post(twin_url + "/duplicate-decision", headers=access, json=decision)
    assert decided.status_code == 200
    after = client.get(api + "/analytics", headers=access).json()
    assert after["totals"]["verified"] == "29.38"
    assert after["dashboard"]["tax"]["known"]["amount"] == "4.70"
    restored = client.post(
        twin_url + "/duplicate-decision",
        headers=access,
        json={**decision, "action": "restore", "revision": decided.json()["revision"]},
    )
    assert restored.status_code == 200
    assert client.get(api + "/analytics", headers=access).json()["counts"]["possible_duplicate"] == 1

    with service.db.session(write=True) as session:
        from sqlalchemy import delete

        session.execute(delete(FXRow))
    pending = client.get(api + "/analytics", headers=access).json()
    assert pending["counts"]["fx_pending"] == 1 and pending["totals"]["verified"] == "0.00"
    assert pending["dashboard"]["tax"]["known"] is None


def test_reconciliation_groups_same_transfer_and_never_counts_it_again(harness):
    client, service = harness
    workspace, auth = new(client)
    other, other_auth = new(client)
    path = f"/api/workspaces/{workspace}"
    names = ("clean_gst.png", "payment_success.png", "payment_history.png")
    batch = upload(
        client, workspace, auth, *((name, (FIXTURES / name).read_bytes(), "image/png") for name in names)
    )
    assert batch.status_code == 202
    invoice_id, confirmation_id, history_id = [item["receipt_id"] for item in batch.json()["files"]]
    for _ in names:
        process_next(service)
    payload = {"filename": "statement.csv", "content": (FIXTURES / "transactions.csv").read_text()}
    preview = client.post(f"{path}/payments/import", headers=auth, json=payload)
    assert preview.status_code == 200
    assert not preview.json()["committed"]
    assert {record["status"] for record in preview.json()["rows"]} == {"successful", "pending", "failed"}
    for duplicate in (False, True):
        imported = client.post(f"{path}/payments/import", headers=auth, json={**payload, "preview": False})
        assert imported.status_code == 200
        assert imported.json()["duplicate"] is duplicate
    view = client.get(f"{path}/reconciliation", headers=auth).json()
    debit = next(
        payment
        for payment in view["payments"]
        if payment["status"] == "successful" and payment["direction"] == "outgoing"
    )
    assert debit["merchant"] == "Demo Garden Cafe"
    assert debit["reference"] == "••••0001"
    assert {source["receipt_id"] for source in debit["sources"]} == {confirmation_id, history_id, None}
    csv_source = next(source for source in debit["sources"] if source["csv_row"])
    private_path = f"{path}/payments/import/{csv_source['import_id']}/source"
    assert client.get(private_path, headers=auth).text == payload["content"]
    assert client.get(private_path, headers=other_auth).status_code == 404
    assert all(source["evidence"]["amount"] for source in debit["sources"] if source["receipt_id"])
    assert debit["suggestions"][0]["receipt_id"] == invoice_id
    assert [(row["status"], row["direction"]) for row in view["payments"] if row["state"] == "held"] == [
        ("failed", "outgoing"),
        ("successful", "incoming"),
        ("pending", "outgoing"),
    ]
    request = {"revision": 0, "payment_id": debit["id"], "receipt_id": invoice_id, "action": "link"}
    assert client.get(f"{path}/reconciliation", headers=other_auth).status_code == 404
    assert (
        client.post(f"/api/workspaces/{other}/reconciliation", headers=other_auth, json=request).status_code
        == 404
    )
    assert client.post(f"{path}/reconciliation", headers=auth, json=request).status_code == 200
    assert client.post(f"{path}/reconciliation", headers=auth, json=request).status_code == 409
    linked = client.get(f"{path}/analytics", headers=auth).json()
    assert linked["totals"]["verified"] == "850.00"
    assert linked["reconciliation_summary"]["reconciled"] == 1
    expense = next(row for row in linked["rows"] if row["id"] == invoice_id)
    assert (expense["paid"], expense["due"], expense["payment_state"]) == ("850.00", "0.00", "reconciled")
    csv_report = client.get(f"{path}/export", headers=auth).text
    assert "reconciled,850.00,0.00" in csv_report
    assert linked["fingerprint"] in csv_report
    unlinked = client.post(
        f"{path}/reconciliation", headers=auth, json={**request, "revision": 1, "action": "unlink"}
    )
    assert unlinked.status_code == 200
    updated = client.get(f"{path}/reconciliation", headers=auth).json()
    assert updated["expenses"][0]["due"] == "850.00"
    assert [action["action"] for action in updated["audit"]] == ["unlink", "link"]


def test_csv_partial_payments_and_stale_links(harness):
    client, service = harness
    workspace, auth = new(client)
    path = f"/api/workspaces/{workspace}"
    source = FIXTURES / "clean_gst.png"
    invoice_id = upload(client, workspace, auth, (source.name, source.read_bytes(), "image/png")).json()[
        "files"
    ][0]["receipt_id"]
    process_next(service)
    source = (
        "name,when,withdrawal,deposit,bank_status,ref\n"
        "Demo Garden Cafe,01/12/2026,200,,completed,ORIGINAL00001\n"
        "Demo Garden Cafe,01/12/2026,400,,completed,ORIGINAL00002\n"
        "Demo Garden Cafe,01/12/2026,300,,completed,ORIGINAL00003\n"
        "Demo Garden Cafe,01/12/2026,300,300,completed,ORIGINAL00004\n"
        "bad,shape\n"
    )
    mapping = {
        "merchant": "name",
        "date": "when",
        "debit": "withdrawal",
        "credit": "deposit",
        "status": "bank_status",
        "reference": "ref",
    }
    response = client.post(
        f"{path}/payments/import",
        headers=auth,
        json={
            "filename": "custom.csv",
            "content": source,
            "columns": mapping,
            "date_order": "day_first",
            "default_currency": "INR",
            "preview": False,
        },
    )
    assert response.status_code == 200
    assert response.json()["rows"][0]["date"] == "2026-12-01"
    assert "conflicting_amounts" in response.json()["rows"][3]["issues"]
    assert "column_count" in response.json()["rows"][4]["issues"]
    payments = client.get(f"{path}/reconciliation", headers=auth).json()["payments"]
    for index, payment in enumerate(payments[:3]):
        linked = client.post(
            f"{path}/reconciliation",
            headers=auth,
            json={
                "revision": min(index, 2),
                "payment_id": payment["id"],
                "receipt_id": invoice_id,
                "action": "link",
            },
        )
        assert linked.status_code == (200 if index < 2 else 409)
    view = client.get(f"{path}/reconciliation", headers=auth).json()
    assert (view["expenses"][0]["paid"], view["expenses"][0]["due"]) == ("600.00", "250.00")
    assert view["expenses"][0]["payment_state"] == "partial"
    correction = client.patch(
        f"/api/receipts/{invoice_id}",
        headers=auth,
        json={"revision": 1, "changes": {"merchant": "Revised merchant"}},
    )
    assert correction.status_code == 200
    view = client.get(f"{path}/reconciliation", headers=auth).json()
    assert [payment["state"] for payment in view["payments"][:2]] == ["stale", "stale"]
    assert view["expenses"][0]["due"] == "850.00"


def test_shared_expense_multi_payer_settlement_keeps_single_merchant_spending(harness):
    from uuid import uuid4

    client, service = harness
    workspace, auth = new(client)
    _, other_auth = new(client)
    path = f"/api/workspaces/{workspace}"
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (960, 530), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
    for index, line in enumerate(
        (
            "Lakeside Lodging",
            "Synthetic sample",
            "Invoice No: TRIP-12000",
            "Date: 2026-12-09",
            "Currency: INR",
            "Grand Total INR 12000.00",
        )
    ):
        draw.text((55, 52 + index * 70), line, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    receipt = upload(client, workspace, auth, ("synthetic-trip.png", buffer.getvalue(), "image/png")).json()[
        "files"
    ][0]["receipt_id"]
    process_next(service)
    assert client.get(f"{path}/analytics", headers=auth).json()["totals"]["verified"] == "12000.00"
    created = client.post(
        f"{path}/groups",
        headers=auth,
        json={
            "name": "December trip",
            "currency": "INR",
            "participants": ["Ashutosh", "Rahul", "Aman", "Rohan"],
        },
    )
    assert created.status_code == 201
    group = f"{path}/groups/{created.json()['id']}"
    assert client.get(group, headers=other_auth).status_code == 404
    detail = client.get(group, headers=auth).json()
    ashutosh, rahul, aman, rohan = [person["id"] for person in detail["participants"]]
    split_data = {
        "receipt_id": receipt,
        "amount": "12000.00",
        "method": "equal",
        "revision": 0,
        "request_key": str(uuid4()),
        "shares": {person: "" for person in (ashutosh, rahul, aman, rohan)},
        "paid": {ashutosh: "6000", rahul: "2000", aman: "1000", rohan: "3000"},
    }
    preview = client.post(f"{group}/allocations", headers=auth, json={**split_data, "preview": True})
    assert preview.status_code == 200, preview.text
    assert set(preview.json()["shares"].values()) == {"3000.00"}
    assert client.post(f"{group}/allocations", headers=auth, json=split_data).status_code == 200
    detail = client.get(group, headers=auth).json()
    assert detail["balances"][ashutosh]["net"] == "3000.00"
    assert detail["balances"][rahul]["net"] == "-1000.00"
    assert detail["balances"][aman]["net"] == "-2000.00"
    assert detail["balances"][rohan]["net"] == "0.00"
    transfer = {
        "kind": "settlement",
        "amount": "500",
        "sender": rahul,
        "receiver": ashutosh,
        "date": "2026-12-12",
        "status": "pending",
        "revision": 1,
        "request_key": str(uuid4()),
    }
    assert client.post(f"{group}/transfers", headers=auth, json=transfer).status_code == 200
    assert client.post(f"{group}/transfers", headers=auth, json=transfer).json()["replayed"]
    pending = client.get(group, headers=auth).json()
    assert pending["balances"][rahul]["net"] == "-1000.00"
    transfer_id = pending["transfers"][0]["id"]
    confirm = client.post(
        f"{group}/transfers/{transfer_id}/decision",
        headers=auth,
        json={
            "action": "confirm",
            "revision": 2,
            "request_key": str(uuid4()),
        },
    )
    assert confirm.status_code == 200
    detail = client.get(group, headers=auth).json()
    assert detail["allocated_total"] == "12000.00"
    assert detail["balances"][rahul]["net"] == "-500.00"
    assert detail["balances"][ashutosh]["net"] == "2500.00"
    assert detail["balances"][aman]["net"] == "-2000.00"
    assert sum(Decimal(row["net"]) for row in detail["balances"].values()) == 0
    snapshot = client.get(f"{path}/analytics", headers=auth).json()
    assert snapshot["totals"]["verified"] == "12000.00"
    assert client.get(f"{group}/export?format=pdf", headers=other_auth).status_code == 404
    for fmt in ("csv", "pdf"):
        report = client.get(f"{group}/export?format={fmt}", headers=auth)
        assert report.status_code == 200
        assert report.headers["X-Receipt-Fingerprint"] == detail["fingerprint"]
        if fmt == "pdf":
            assert report.content.startswith(b"%PDF")
        else:
            assert "12000.00" in report.text
    answer = client.post(
        f"{path}/assistant/query",
        headers=auth,
        json={"question": "How much does Rahul owe in December trip?"},
    ).json()
    assert "Rahul owes INR 500.00" in answer["answer"]
    assert answer["fingerprint"] == detail["fingerprint"]


def test_group_fund_never_creates_spending_and_cannot_spend_unreceived_cash(harness):
    from uuid import uuid4

    client, service = harness
    workspace, auth = new(client)
    path = f"/api/workspaces/{workspace}"
    fixture = FIXTURES / "clean_gst.png"
    receipt = upload(client, workspace, auth, (fixture.name, fixture.read_bytes(), "image/png")).json()[
        "files"
    ][0]["receipt_id"]
    process_next(service)
    group_id = client.post(
        f"{path}/groups",
        headers=auth,
        json={
            "name": "Event Fund",
            "currency": "INR",
            "participants": ["Riya", "Hana"],
        },
    ).json()["id"]
    group = f"{path}/groups/{group_id}"
    riya, hana = [person["id"] for person in client.get(group, headers=auth).json()["participants"]]

    def transfer(kind, amount, revision, *, sender=None, receiver=None):
        return client.post(
            f"{group}/transfers",
            headers=auth,
            json={
                "kind": kind,
                "amount": amount,
                "date": "2026-12-12",
                "sender": sender,
                "receiver": receiver,
                "revision": revision,
                "request_key": str(uuid4()),
            },
        )

    assert transfer("contribution", "700", 0, sender=riya).status_code == 200
    assert client.get(f"{path}/analytics", headers=auth).json()["totals"]["verified"] == "850.00"
    split_data = {
        "receipt_id": receipt,
        "amount": "850",
        "method": "weighted",
        "revision": 1,
        "request_key": str(uuid4()),
        "shares": {riya: "3", hana: "1"},
        "paid": {"fund": "500", hana: "350"},
    }
    assert (
        client.post(
            f"{group}/allocations", headers=auth, json={**split_data, "paid": {"fund": "750"}}
        ).status_code
        == 422
    )
    assert client.post(f"{group}/allocations", headers=auth, json=split_data).status_code == 200
    assert transfer("reimbursement", "225", 2, receiver=hana).status_code == 422
    assert transfer("reimbursement", "125", 2, receiver=hana).status_code == 200
    assert transfer("fund_return", "25", 3, receiver=riya).status_code == 200
    detail = client.get(group, headers=auth).json()
    assert detail["fund"] == {
        "contributions": "700.00",
        "spent": "500.00",
        "returned": "25.00",
        "reimbursed": "125.00",
        "remaining": "50.00",
    }
    assert detail["allocated_total"] == "850.00"
    assert client.get(f"{path}/analytics", headers=auth).json()["totals"]["verified"] == "850.00"
    assert sum(Decimal(row["net"]) for row in detail["balances"].values()) == Decimal(50)


def test_manual_expense_is_canonical_scoped_and_idempotent(harness):
    from uuid import uuid4

    client, _ = harness
    workspace, auth = new(client)
    _, other_auth = new(client)
    path = f"/api/workspaces/{workspace}"
    body = {
        "request_key": str(uuid4()),
        "merchant": "Manual bus fare",
        "total": "100.00",
        "currency": "INR",
        "date": "2026-12-09",
    }
    saved = client.post(f"{path}/expenses/manual", headers=auth, json=body)
    assert saved.status_code == 201
    receipt = saved.json()["receipt_id"]
    assert client.post(f"{path}/expenses/manual", headers=auth, json=body).json()["receipt_id"] == receipt
    assert (
        client.post(f"{path}/expenses/manual", headers=auth, json={**body, "total": "101.00"}).status_code
        == 409
    )
    assert client.post(f"{path}/expenses/manual", headers=other_auth, json=body).status_code == 404
    detail = client.get(f"/api/receipts/{receipt}", headers=auth).json()
    assert detail["source_type"] == "manual"
    assert detail["fields"]["total"]["status"] == "confirmed"
    assert detail["fields"]["category"]["value"] == "other"
    assert not detail["fields"]["total"]["evidence_ref"]
    assert detail["tax"] is None
    original = client.get(f"/api/receipts/{receipt}/original", headers=auth).json()
    assert original["type"] == "user_entered_expense"
    assert original["total"] == "100.00"
    assert client.get(f"/api/receipts/{receipt}/original", headers=other_auth).status_code == 404
    snapshot = client.get(f"{path}/analytics", headers=auth).json()
    assert snapshot["totals"]["verified"] == "100.00"
    assert snapshot["counts"]["verified"] == 1


def test_received_refund_evidence_never_reduces_verified_spend_twice(harness):
    client, service = harness
    workspace, auth = new(client)
    path = f"/api/workspaces/{workspace}"
    names = ["clean_gst.png", "refund.png"]
    batch = upload(
        client, workspace, auth, *((name, (FIXTURES / name).read_bytes(), "image/png") for name in names)
    )
    purchase, refund = [item["receipt_id"] for item in batch.json()["files"]]
    for _ in names:
        process_next(service)
    snapshot = client.get(f"{path}/analytics", headers=auth).json()
    assert snapshot["totals"]["verified"] == "500.00"
    csv_body = {
        "filename": "refunds.csv",
        "preview": False,
        "content": "merchant,date,amount,currency,direction,status,reference\n"
        "Demo Outfitters,2026-12-03,350.00,INR,credit,refunded,RETURN00001\n"
        "Demo Outfitters,2026-12-03,100.00,INR,credit,successful,INCOMING00001\n",
    }
    assert client.post(f"{path}/payments/import", headers=auth, json=csv_body).status_code == 200
    view = client.get(f"{path}/reconciliation", headers=auth).json()
    credit, incoming = view["payments"]
    assert incoming["state"] == "held"
    assert credit["suggestions"][0]["receipt_id"] == refund
    body = {"revision": 0, "payment_id": credit["id"], "action": "link"}
    assert (
        client.post(f"{path}/reconciliation", headers=auth, json={**body, "receipt_id": purchase}).status_code
        == 409
    )
    assert (
        client.post(f"{path}/reconciliation", headers=auth, json={**body, "receipt_id": refund}).status_code
        == 200
    )
    snapshot = client.get(f"{path}/analytics", headers=auth).json()
    assert snapshot["totals"]["verified"] == "500.00"
    assert snapshot["totals"]["refunds"] == "-350.00"
    assert next(row for row in snapshot["rows"] if row["id"] == refund)["payment_state"] == "reconciled"
