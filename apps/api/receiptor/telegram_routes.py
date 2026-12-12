import secrets
import time
from typing import Annotated

from fastapi import Header, Request
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from .db import TelegramBinding, TelegramPairing, TelegramPreference
from .notifications import NotificationPreferences, cancel_notifications, next_summary, preferences_for
from .telegram import TelegramCapture, create_pairing, telegram_ready, webhook_key

Auth = Annotated[str | None, Header(alias="Authorization")]


def register_telegram_routes(api, service, owner, error):
    settings, db = service.settings, service.db
    prefix = "/api/workspaces/{workspace_id}/telegram"

    @api.get(prefix)
    def status(workspace_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            binding = session.scalar(
                select(TelegramBinding).where(TelegramBinding.workspace_id == workspace.id)
            )
            ready = telegram_ready(settings) and not workspace.demo
            return {
                "available": ready,
                "connected": binding is not None,
                "connected_at": binding.created if binding else None,
                "mode": settings.telegram_mode if ready else None,
                "preferences": preferences_for(session, workspace.id).model_dump(),
            }

    @api.patch(prefix + "/notifications")
    def notifications(workspace_id: str, body: NotificationPreferences, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            if workspace.demo or not telegram_ready(settings):
                error(503, "telegram_unavailable", "Telegram notifications are unavailable in this workspace")
            if bool(body.quiet_start) != bool(body.quiet_end):
                error(422, "quiet_hours", "Enter both quiet hours or clear both")
            saved = session.get(TelegramPreference, workspace.id)
            data = body.model_dump()
            if not saved:
                session.add(
                    TelegramPreference(
                        workspace_id=workspace.id,
                        data=data,
                        next_summary=next_summary(body, int(time.time())),
                    )
                )
            else:
                if any(saved.data.get(key) != data[key] for key in ("enabled", "summary", "timezone")):
                    saved.next_summary = next_summary(body, int(time.time()))
                saved.data = data
        service.wake.set()
        return data

    @api.post(prefix + "/pair")
    def pair(workspace_id: str, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            if not telegram_ready(settings) or workspace.demo:
                error(503, "telegram_unavailable", "Telegram capture is unavailable in this workspace")
            if session.scalar(
                select(TelegramBinding.user_id).where(TelegramBinding.workspace_id == workspace.id)
            ):
                error(409, "telegram_connected", "Revoke the existing Telegram connection first")
            code, expires = create_pairing(session, workspace)
        return {"url": f"https://t.me/{settings.telegram_bot_username}?start={code}", "expires": expires}

    @api.delete(prefix)
    def revoke(workspace_id: str, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            session.execute(delete(TelegramBinding).where(TelegramBinding.workspace_id == workspace.id))
            session.execute(delete(TelegramPairing).where(TelegramPairing.workspace_id == workspace.id))
            cancel_notifications(session, workspace.id)
        return {"connected": False}

    @api.post("/api/telegram/webhook", include_in_schema=False)
    async def webhook(
        request: Request, x_telegram_bot_api_secret_token: Annotated[str | None, Header()] = None
    ):
        key = webhook_key(settings)
        if not telegram_ready(settings) or settings.telegram_mode != "webhook":
            error(404, "not_found", "Resource was not found")
        supplied = x_telegram_bot_api_secret_token or ""
        if not supplied.isascii() or not secrets.compare_digest(supplied, key):
            error(401, "telegram_unauthorized", "Telegram verification failed")
        try:
            payload = await request.json()
        except (ValueError, UnicodeError):
            error(400, "telegram_invalid_update", "Invalid Telegram update")

        def receive():
            adapter = TelegramCapture(service, api.state.get_telegram_transport())
            try:
                reply = adapter.handle(payload)
            except RuntimeError:
                error(503, "telegram_temporarily_unavailable", "Telegram file unavailable")
            if reply:
                try:
                    adapter.deliver_reply(reply)
                except RuntimeError:
                    # The update is already durable. Replaying it would not safely recover the reply.
                    return {"ok": True, "reply_delivered": False}
            return {"ok": True}

        return await run_in_threadpool(receive)
