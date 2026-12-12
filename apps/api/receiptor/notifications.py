"""Workspace-scoped Telegram preferences and the transactional delivery outbox."""

import time
from datetime import datetime, timedelta
from datetime import time as clock_time
from typing import Literal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from sqlalchemy import select, update

from .db import Counter, TelegramBinding, TelegramNotification, TelegramPreference, Workspace, uid
from .schema import StrictModel

EVENT_TTL = 7 * 86400
RETRY_DELAYS = (15, 60, 300)
DELIVERY_LEASE = 45
COOLDOWN = "telegram_notification_cooldown"


class NotificationPreferences(StrictModel):
    enabled: bool = True
    uploads: bool = True
    started: bool = False
    processing: bool = True
    financial: bool = True
    review: bool = True
    reconciliation: bool = True
    shared: bool = True
    usage: bool = True
    summary: Literal["off", "daily", "weekly"] = "off"
    timezone: str = Field("UTC", max_length=64)
    quiet_start: str | None = Field(None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    quiet_end: str | None = Field(None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use an IANA time zone such as Asia/Kolkata") from None
        return value


def binding_for(session, workspace_id):
    return session.scalar(select(TelegramBinding).where(TelegramBinding.workspace_id == workspace_id))


def cancel_notifications(session, workspace_id):
    session.execute(
        update(TelegramNotification)
        .where(
            TelegramNotification.workspace_id == workspace_id,
            TelegramNotification.state.in_(("queued", "sending")),
        )
        .values(state="cancelled", claim=None, payload={})
    )


def preferences_for(session, workspace_id):
    saved = session.get(TelegramPreference, workspace_id)
    return NotificationPreferences.model_validate(saved.data) if saved else NotificationPreferences()


def next_summary(preferences, now):
    if not preferences.enabled or preferences.summary == "off":
        return None
    local = datetime.fromtimestamp(now, ZoneInfo(preferences.timezone))
    day = local.date()
    if preferences.summary == "weekly":
        day += timedelta(days=(7 - day.weekday()) % 7)
    send = datetime.combine(day, clock_time(9), local.tzinfo)
    if send <= local:
        send += timedelta(days=7 if preferences.summary == "weekly" else 1)
    return int(send.timestamp())


def quiet_until(preferences, now):
    if not (preferences.quiet_start and preferences.quiet_end):
        return now
    start, end = map(clock_time.fromisoformat, (preferences.quiet_start, preferences.quiet_end))
    local = datetime.fromtimestamp(now, ZoneInfo(preferences.timezone))
    current = local.time()
    if start == end or (start < end and not start <= current < end):
        return now
    if start > end and end <= current < start:
        return now
    day = local.date() + timedelta(days=start > end and current >= start)
    # Compare in UTC so a fall-back hour cannot make a delivery run early.
    return max(now, int(datetime.combine(day, end, local.tzinfo).replace(fold=1).timestamp()))


def channel_enabled(preferences, channel):
    return preferences.enabled and (
        preferences.summary != "off" if channel == "summary" else getattr(preferences, channel)
    )


def enqueue_notification(
    db, session, workspace_id, event_id, channel, message, *, receipt_id=None, section=None
):
    binding = binding_for(session, workspace_id)
    if binding is None or not channel_enabled(preferences_for(session, workspace_id), channel):
        return
    now = int(time.time())
    session.execute(
        db.insert(TelegramNotification)
        .values(
            workspace_id=workspace_id,
            event_id=event_id,
            binding_created=binding.created,
            channel=channel,
            payload={"text": message[:550], "receipt_id": receipt_id, "section": section},
            due_at=now if channel in ("uploads", "started") else now + 2,
            expires=now + EVENT_TTL,
        )
        .on_conflict_do_nothing(
            index_elements=[TelegramNotification.workspace_id, TelegramNotification.event_id]
        )
    )


def receipt_summary(row):
    merchant = " ".join((row.get("merchant") or row.get("filename") or "Receipt").split())[:110]
    money = (
        f"{row['currency']} {row['total']}" if row.get("currency") and row.get("total") is not None else ""
    )
    return " · ".join(part for part in (merchant, money) if part)


def app_url(settings, *, receipt_id=None, section=None):
    values = {"receipt": receipt_id} if receipt_id else {"section": section} if section else {}
    return settings.frontend_origin.rstrip("/") + "/" + ("?" + urlencode(values) if values else "")


def schedule_summary(db, session, workspace, now):
    from .ledger import make_snapshot

    saved = session.get(TelegramPreference, workspace.id)
    if not saved or saved.next_summary is None or saved.next_summary > now:
        return
    preferences = preferences_for(session, workspace.id)
    scheduled = saved.next_summary
    saved.next_summary = next_summary(preferences, now)
    if not channel_enabled(preferences, "summary") or not binding_for(session, workspace.id):
        return
    snapshot = make_snapshot(session, workspace)
    workspace_period = f"{workspace.period_start or 'any start'} to {workspace.period_end or 'any end'}"
    # This is a snapshot of the selected reporting period, with a daily or weekly delivery cadence.
    enqueue_notification(
        db,
        session,
        workspace.id,
        f"summary:{scheduled}",
        "summary",
        f"Spending summary · {snapshot['currency']} {snapshot['totals']['verified']} verified\n"
        f"Workspace reporting period: {workspace_period}. {snapshot['dashboard']['review']} awaiting review.",
        section="Overview",
    )


class NotificationDelivery:
    def __init__(self, db, settings, transport):
        self.db, self.settings, self.transport = db, settings, transport

    def schedule(self, now):
        with self.db.session(write=True) as session:
            due = session.scalars(
                select(Workspace)
                .join(TelegramPreference)
                .where(~Workspace.deleting, TelegramPreference.next_summary <= now)
                .limit(6)
                .with_for_update(skip_locked=True, of=Workspace)
            ).all()
            for workspace in due:
                schedule_summary(self.db, session, workspace, now)

    def claim(self, now):
        with self.db.session(write=True) as session:
            # Telegram has no send idempotency key. A stopped sender may have already delivered.
            session.execute(
                update(TelegramNotification)
                .where(TelegramNotification.state == "sending", TelegramNotification.due_at <= now)
                .values(state="uncertain", claim=None, payload={})
            )
            cooldown = session.get(Counter, COOLDOWN)
            if cooldown and cooldown.expires > now:
                return None
            eligible = (
                TelegramNotification.state == "queued",
                TelegramNotification.due_at <= now,
                TelegramNotification.expires > now,
            )
            first = session.scalar(
                select(TelegramNotification)
                .where(*eligible)
                .order_by(TelegramNotification.due_at, TelegramNotification.event_id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if first is None:
                return None
            events = session.scalars(
                select(TelegramNotification)
                .where(*eligible, TelegramNotification.workspace_id == first.workspace_id)
                .order_by(TelegramNotification.due_at, TelegramNotification.event_id)
                .limit(6)
                .with_for_update(skip_locked=True)
            ).all()
            token = uid()
            for event in events:
                event.claim, event.state, event.due_at = token, "sending", now + DELIVERY_LEASE
            return first.workspace_id, token

    def deliver(self, now=None):
        from .telegram import Reply, TelegramDeliveryError

        now = int(time.time()) if now is None else now
        claimed = self.claim(now)
        if not claimed:
            return False
        workspace_id, token = claimed
        with self.db.session(write=True) as session:
            workspace = session.scalar(
                select(Workspace).where(Workspace.id == workspace_id).with_for_update(read=True)
            )
            events = session.scalars(
                select(TelegramNotification)
                .where(
                    TelegramNotification.workspace_id == workspace_id,
                    TelegramNotification.claim == token,
                    TelegramNotification.state == "sending",
                )
                .order_by(TelegramNotification.event_id)
                .with_for_update()
            ).all()
            binding = binding_for(session, workspace_id)
            preferences = preferences_for(session, workspace_id)
            active = []
            for event in events:
                event.claim = None
                if (
                    workspace is None
                    or workspace.deleting
                    or not binding
                    or binding.chat_id != binding.user_id
                    or binding.created != event.binding_created
                    or not channel_enabled(preferences, event.channel)
                ):
                    event.state, event.payload = "cancelled", {}
                    continue
                until = quiet_until(preferences, now)
                if until > now:
                    event.state, event.due_at = "queued", until
                    continue
                active.append(event)
            if not active:
                return True
            destination = active[0].payload if len(active) == 1 else {}
            url = app_url(
                self.settings, receipt_id=destination.get("receipt_id"), section=destination.get("section")
            )
            messages = list(dict.fromkeys(event.payload["text"] for event in active))
            buttons = (("Open receipt" if destination.get("receipt_id") else "Open Receiptor", url),)
            failure = None
            try:
                self.transport.deliver(Reply(binding.chat_id, "\n\n".join(messages), buttons=buttons))
            except TelegramDeliveryError as exc:
                failure = exc
            for event in active:
                event.attempts += 1
                if failure is None:
                    event.state, event.delivered_at, event.payload = "sent", now, {}
                elif failure.retryable and event.attempts <= len(RETRY_DELAYS):
                    delay = max(failure.retry_after, RETRY_DELAYS[event.attempts - 1])
                    event.state, event.due_at = "queued", now + delay
                else:
                    event.state, event.payload = ("uncertain" if failure.uncertain else "failed"), {}
            if failure and failure.retry_after:
                session.execute(
                    self.db.insert(Counter)
                    .values(key=COOLDOWN, count=0, expires=now + failure.retry_after)
                    .on_conflict_do_update(
                        index_elements=[Counter.key],
                        set_={"expires": now + failure.retry_after},
                        where=Counter.expires < now + failure.retry_after,
                    )
                )
        return True
