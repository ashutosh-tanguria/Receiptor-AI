from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from receiptor.config import Settings
from receiptor.db import TelegramPairing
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
    assert len(first_transport.responses) == 2

    restarted = create_app(settings, start_worker=False)
    with TestClient(restarted) as client:
        transport = PollTransport([[photo_update]])
        with pytest.raises(KeyboardInterrupt):
            run(TelegramCapture(restarted.state.service, transport))
        assert transport.offsets == [None, 103]
        assert not transport.responses
        rows = client.get(f"{path}/analytics", headers=auth).json()["rows"]
        assert len(rows) == 1 and rows[0]["job"]["state"] == "queued"
