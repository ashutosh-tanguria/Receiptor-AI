"""Private Telegram capture using the same durable upload jobs as the web app."""

import re
import secrets
import time
from dataclasses import dataclass

import httpx
from sqlalchemy import delete, select

from .db import Job, Receipt, TelegramBinding, TelegramPairing, TelegramUpdate, Workspace, digest
from .ledger import make_snapshot, render_csv

CODE_TTL = 600
UPDATE_TTL = 7 * 86400
CODE = re.compile(r"^[A-Za-z0-9_-]{24}$")
FILE_PATH = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.[A-Za-z0-9]{1,8}$")


@dataclass
class Reply:
    chat: int
    text: str = ""
    csv: str | None = None


def telegram_ready(settings):
    return bool(
        settings.telegram_enabled
        and settings.telegram_bot_username
        and settings.telegram_bot_token
        and re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,}", settings.telegram_bot_token.get_secret_value())
        and (settings.telegram_mode == "polling" or webhook_key(settings))
    )


def webhook_key(settings):
    key = settings.telegram_webhook_secret.get_secret_value() if settings.telegram_webhook_secret else ""
    return key if re.fullmatch(r"[A-Za-z0-9_-]{20,256}", key) else ""


def create_pairing(session, workspace):
    session.execute(delete(TelegramPairing).where(TelegramPairing.workspace_id == workspace.id))
    token = secrets.token_urlsafe(18)
    expiry = int(time.time()) + CODE_TTL
    session.add(TelegramPairing(code_hash=digest(token), workspace_id=workspace.id, expires=expiry))
    return token, expiry


def positive_id(raw):
    return raw if type(raw) is int and 0 < raw < 2**52 else None


class TelegramTransport:
    def __init__(self, token, *, transport=None):
        self.api_base = f"https://api.telegram.org/bot{token}/"
        self.file_base = f"https://api.telegram.org/file/bot{token}/"
        self.http = httpx.Client(timeout=12, follow_redirects=False, transport=transport)

    def call(self, method, data=None, *, files=None, timeout=12):
        try:
            response = self.http.post(
                self.api_base + method,
                data=data if files else None,
                json=data if not files else None,
                files=files,
                timeout=timeout,
            )
            response.raise_for_status()
            body = response.json()
            if body.get("ok") is not True:
                raise RuntimeError("Telegram API did not accept the request")
            return body.get("result")
        except (httpx.HTTPError, ValueError, AttributeError):
            raise RuntimeError("Telegram request failed") from None

    def file(self, identifier, cap):
        result = self.call("getFile", {"file_id": identifier})
        path = result.get("file_path", "") if isinstance(result, dict) else ""
        size = result.get("file_size") if isinstance(result, dict) else None
        if not isinstance(path, str) or not FILE_PATH.fullmatch(path) or (type(size) is int and size > cap):
            raise ValueError("File is oversized or unavailable")
        data = bytearray()
        try:
            with self.http.stream("GET", self.file_base + path) as response:
                response.raise_for_status()
                for block in response.iter_bytes():
                    data.extend(block)
                    if len(data) > cap:
                        raise ValueError("File exceeds the upload limit")
        except httpx.HTTPError:
            raise RuntimeError("Telegram file download failed") from None
        return bytes(data)

    def deliver(self, reply):
        if reply.csv is not None:
            self.call(
                "sendDocument",
                {"chat_id": reply.chat},
                files={
                    "document": ("receiptor-ledger.csv", reply.csv.encode(), "text/csv"),
                },
            )
        elif reply.text:
            self.call(
                "sendMessage", {"chat_id": reply.chat, "text": reply.text, "disable_web_page_preview": True}
            )


class TelegramCapture:
    def __init__(self, service, transport):
        self.service = service
        self.db = service.db
        self.transport = transport
        self.cap = service.settings.max_upload_size_mb * 1_048_576

    def _marked(self, session, update):
        now = int(time.time())
        return (
            session.execute(
                self.db.insert(TelegramUpdate)
                .values(update_id=update, expires=now + UPDATE_TTL)
                .on_conflict_do_nothing(index_elements=[TelegramUpdate.update_id])
                .returning(TelegramUpdate.update_id)
            ).scalar_one_or_none()
            is not None
        )

    @staticmethod
    def _linked(session, user, chat, *, write=False):
        query = (
            select(Workspace)
            .join(TelegramBinding)
            .where(
                TelegramBinding.user_id == user,
                TelegramBinding.chat_id == chat,
                ~Workspace.deleting,
            )
        )
        return session.scalar(query.with_for_update(of=Workspace, read=not write))

    def _pair(self, session, user, chat, code):
        if not CODE.fullmatch(code):
            return False
        pairing = session.get(TelegramPairing, digest(code))
        if not pairing:
            return False
        workspace = session.scalar(
            select(Workspace)
            .where(Workspace.id == pairing.workspace_id, ~Workspace.deleting)
            .with_for_update()
        )
        if workspace is None:
            return False
        pairing = session.scalar(
            select(TelegramPairing)
            .where(TelegramPairing.code_hash == digest(code))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not pairing or pairing.consumed or pairing.expires < int(time.time()):
            return False
        user_binding = session.get(TelegramBinding, user)
        if user_binding and user_binding.workspace_id != workspace.id:
            return False
        existing = session.scalar(select(TelegramBinding).where(TelegramBinding.workspace_id == workspace.id))
        if existing and existing.user_id != user:
            return False
        if not existing:
            bound = session.execute(
                self.db.insert(TelegramBinding)
                .values(user_id=user, chat_id=chat, workspace_id=workspace.id)
                .on_conflict_do_nothing()
                .returning(TelegramBinding.user_id)
            ).scalar_one_or_none()
            if bound is None:
                return False
        pairing.consumed = True
        return True

    def prepare(self, payload):
        if not isinstance(payload, dict):
            return None
        update = positive_id(payload.get("update_id"))
        message = payload.get("message")
        if not update or not isinstance(message, dict):
            return None
        sender, target = message.get("from"), message.get("chat")
        if not isinstance(sender, dict) or not isinstance(target, dict):
            return None
        user, chat = positive_id(sender.get("id")), positive_id(target.get("id"))
        if (
            not user
            or not chat
            or target.get("type") != "private"
            or sender.get("is_bot") is not False
            or user != chat
        ):
            return None
        return update, user, chat, message

    def handle(self, payload):
        context = self.prepare(payload)
        if not context:
            return None
        update, user, chat, message = context
        text = message.get("text", "")
        command, _, arg = text.strip().partition(" ") if isinstance(text, str) else ("", "", "")
        command = command.partition("@")[0]
        with self.db.session(write=True) as session:
            if session.get(TelegramUpdate, update):
                return None
            workspace = self._linked(session, user, chat, write=True)
            if command in ("/start", "/connect") and arg:
                if not self._marked(session, update):
                    return None
                paired = self._pair(session, user, chat, arg.strip())
                return Reply(
                    chat,
                    "Workspace connected. Send a JPG, PNG or PDF to queue it for processing."
                    if paired
                    else "Pairing failed. Open your workspace to get a new code. Existing connections can be revoked there.",
                )
            if not workspace:
                if not self._marked(session, update):
                    return None
                return Reply(
                    chat, "Open your Receiptor workspace and use Telegram capture to create a pairing link."
                )
            if command:
                if not self._marked(session, update):
                    return None
                if command == "/disconnect":
                    session.delete(session.get(TelegramBinding, user))
                    return Reply(chat, "This chat has been disconnected.")
                if command in ("/summary", "/pending", "/report", "/status"):
                    snapshot = make_snapshot(session, workspace)
                    if command == "/report":
                        return Reply(chat, csv=render_csv(snapshot))
                    if command == "/summary":
                        return Reply(
                            chat,
                            f"Verified spending {snapshot['currency']} {snapshot['totals']['verified']} in your workspace reporting period.",
                        )
                    if command == "/status" and arg.strip():
                        reference = arg.strip()
                        receipt = session.scalar(
                            select(Receipt).where(
                                Receipt.workspace_id == workspace.id, Receipt.id == reference
                            )
                        )
                        if not receipt:
                            return Reply(chat, "That receipt reference is unavailable in this workspace.")
                        row = next(row for row in snapshot["rows"] if row["id"] == receipt.id)
                        state = row["job"]["state"]
                        if state in ("queued", "processing", "retryable", "failed"):
                            return Reply(chat, f"Receipt {state}. Open Receiptor to inspect or retry it.")
                        merchant = row["merchant"] or "Merchant unresolved"
                        amount = (
                            f"{row['currency']} {row['total']}"
                            if row["currency"] and row["total"]
                            else "Amount unresolved"
                        )
                        inclusion = row["inclusion"].replace("_", " ")
                        return Reply(chat, f"{merchant[:120]} · {amount} · {inclusion}")
                    processing = session.scalar(
                        select(Job.id)
                        .where(Job.workspace_id == workspace.id, Job.state == "processing")
                        .limit(1)
                    )
                    return Reply(
                        chat,
                        f"{snapshot['dashboard']['review']} records need review. Processing {'active' if processing else 'idle'}.",
                    )
                return Reply(
                    chat,
                    "Send a photo or PDF. Use /status <reference>, /pending, /summary, /report or /disconnect.",
                )
            workspace_id = workspace.id
            now = int(time.time())
            if not self.db.reserve(session, f"telegram_upload:{workspace_id}:{now // 3600}", 25, now + 7200):
                if not self._marked(session, update):
                    return None
                return Reply(chat, "Workspace capture limit reached. Try again later.")

        item = message.get("document")
        filename = ""
        if isinstance(item, dict):
            filename = (
                item.get("file_name") if isinstance(item.get("file_name"), str) else "telegram-document"
            )
        elif isinstance(message.get("photo"), list):
            photos = [entry for entry in message["photo"][:20] if isinstance(entry, dict)]
            acceptable = [
                entry
                for entry in photos
                if type(entry.get("file_size", 0)) is int and 0 <= entry.get("file_size", 0) <= self.cap
            ]
            item = acceptable[-1] if acceptable else None
            filename = "telegram-photo.jpg"
        identifier = item.get("file_id") if isinstance(item, dict) else None
        size = item.get("file_size") if isinstance(item, dict) else None
        if not isinstance(identifier, str) or not 1 <= len(identifier) <= 256:
            return self._reject(
                update, chat, "Send a supported JPG, PNG or PDF under the workspace file limit."
            )
        if type(size) is int and size > self.cap:
            return self._reject(update, chat, "This attachment exceeds the upload limit.")
        try:
            raw = self.transport.file(identifier, self.cap)
        except ValueError:
            return self._reject(update, chat, "This attachment is oversized or unavailable.")
        with self.db.session(write=True) as session:
            workspace = self._linked(session, user, chat, write=True)
            if not self._marked(session, update):
                return None
            if not workspace or workspace.id != workspace_id:
                return Reply(chat, "The workspace connection changed. Pair again before sending documents.")
            result = self.service.enqueue(session, workspace, [(filename, raw)], f"tg-{update}")[0]
            if result.get("error"):
                return Reply(chat, result["error"])
            reference = result["receipt_id"]
        self.service.wake.set()
        return Reply(chat, f"Receipt queued. Use /status {reference} to check its processing result.")

    def _reject(self, update, chat, reason):
        with self.db.session(write=True) as session:
            return Reply(chat, reason) if self._marked(session, update) else None

    def expire(self):
        now = int(time.time())
        with self.db.session(write=True) as session:
            session.execute(delete(TelegramPairing).where(TelegramPairing.expires < now))
            session.execute(delete(TelegramUpdate).where(TelegramUpdate.expires < now))
