"""Workspace-scoped Telegram preferences and the transactional delivery outbox."""

import logging
import time
from datetime import datetime, timedelta
from datetime import time as clock_time
from html import escape
from typing import Literal
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from sqlalchemy import select, update

from .db import Counter, TelegramBinding, TelegramNotification, TelegramPreference, Workspace, uid
from .schema import StrictModel

LOG = logging.getLogger("receiptor")
DIVIDER = "━━━━━━━━━━━━━━━━━━━━"
ROUTINE = {"uploads", "started"}
EVENT_TTL = 7 * 86400
RETRY_DELAYS = (15, 60, 300)
DELIVERY_LEASE = 45
COOLDOWN = "telegram_notification_cooldown"


class NotificationPreferences(StrictModel):
    enabled: bool = True
    uploads: bool = False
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
    return (
        channel not in ROUTINE
        and preferences.enabled
        and (preferences.summary != "off" if channel == "summary" else getattr(preferences, channel))
    )


def enqueue_notification(
    db,
    session,
    workspace_id,
    event_id,
    channel,
    message,
    *,
    receipt_id=None,
    section=None,
    receipt_label=None,
):
    binding = binding_for(session, workspace_id)
    if binding is None or not channel_enabled(preferences_for(session, workspace_id), channel):
        return
    now = int(time.time())
    body, html = (message, False) if isinstance(message, str) else (render_outcome(*message), True)
    session.execute(
        db.insert(TelegramNotification)
        .values(
            workspace_id=workspace_id,
            event_id=event_id,
            binding_created=binding.created,
            channel=channel,
            payload={
                "text": body,
                "html": html,
                "receipt_id": receipt_id,
                "section": section,
                "receipt_label": receipt_label,
            },
            due_at=now,
            expires=now + EVENT_TTL,
        )
        .on_conflict_do_nothing(
            index_elements=[TelegramNotification.workspace_id, TelegramNotification.event_id]
        )
    )


def outcome(title, details):
    return title, details


def render_outcome(title, details):
    icon = {
        "EXPENSE VERIFIED": "✅",
        "REVIEW REQUIRED": "⚠️",
        "PROCESSING FAILED": "⚠️",
        "DUPLICATE RECEIPT EXCLUDED": "📎",
        "AI USAGE LIMIT REACHED": "⚠️",
    }.get(title, "🧾")
    body = escape(details[:1800], quote=False)
    for heading in ("Tax Breakdown", "Verification Status", "Attention Required"):
        body = body.replace(f" {heading}\n", f" <b>{heading}</b>\n")
    return f"{DIVIDER}\n\n{icon} <b>{escape(title)}</b>\n\n{body}\n\n{DIVIDER}"


def money_text(currency, amount):
    if amount is None:
        return "Unknown"
    if currency == "INR":
        return f"₹{amount}"
    return f"{currency} {amount}" if currency else f"{amount} (currency unknown)"


def receipt_details(row, *, category=None, reporting_currency=None):
    merchant = " ".join((row.get("merchant") or "Unknown").split())[:110]
    currency = row.get("currency")
    lines = [
        f"🏪 Merchant: {merchant}",
        f"💰 Amount: {money_text(currency, row.get('total'))}",
    ]
    if reporting_currency and currency != reporting_currency and row.get("converted") is not None:
        lines.append(f"💱 Converted amount: {money_text(reporting_currency, row['converted'])}")
    lines.append(f"📅 Date: {row.get('date') or 'Unknown'}")
    if category:
        lines.append(f"📁 Category: {category}")
    return "\n".join(lines)


def spending_status(row):
    return {
        "verified": "Included in verified spending. The issue below affects the breakdown.",
        "outside_period": "Outside the workspace reporting period.",
        "fx_pending": "Outside verified spending while historical FX is pending.",
        "payment_held": "Outside verified spending. This document is held as payment evidence.",
    }.get(row["inclusion"], "Outside verified spending until reviewed.")


def review_details(row, fields, issues):
    reasons = {
        "TOTAL_MISMATCH": "Printed total: the available breakdown does not reconcile.",
        "TAX_COMPONENT_MISMATCH": "Tax: the printed tax amount or components conflict.",
        "DOCUMENT_KIND_REVIEW": "Document type: confirm whether this is an expense, refund or payment.",
        "PAYMENT_PURPOSE_REVIEW": "Payment purpose: confirm whether this was a merchant purchase or a personal transfer.",
        "PAYMENT_DIRECTION_REVIEW": "Payment direction: confirm whether money was sent or received.",
        "PAYMENT_STATUS_REVIEW": "Payment status: confirm whether the transfer was successful, pending or failed.",
        "TOTAL_SEMANTICS_REVIEW": "Printed total: confirm whether this is the total, a payment or a balance.",
    }
    attention = []
    if row["inclusion"] == "fx_pending":
        attention.append("Historical FX: a supported rate is still pending.")
    if row["inclusion"] == "possible_duplicate":
        attention.append("Possible duplicate: compare the candidate receipt before counting this expense.")
    if row["tax_evidence"] == "partial":
        attention.append("Tax: one or more components are missing or unreadable.")
    for flag in row["flags"]:
        prefix, _, field = flag.partition("_")
        field = field.lower()
        reason = " ".join(fields.get(field, {}).get("reasons", []))
        attention.append(
            f"{field.title()}: {reason}"
            if prefix in ("MISSING", "UNVERIFIED", "CONFLICT") and reason
            else reasons.get(flag, flag.replace("_", " ").capitalize() + ".")
        )
    attention.extend(issue.replace("_", " ").capitalize() + "." for issue in issues)
    if not attention:
        attention.append("Confirm the payment direction, status and printed amount against the source.")
    lines = "\n".join(f"• {line}" for line in list(dict.fromkeys(attention))[:5])
    return f"{receipt_details(row)}\n\n🔍 Attention Required\n{lines}\n\n📌 Status: {spending_status(row)}"


def receipt_summary(row):
    return receipt_details(row)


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

    def run(self, stop):
        next_summary = 0
        while not stop.is_set():
            now = int(time.time())
            try:
                if now >= next_summary:
                    next_summary = now + 30
                    self.schedule(now)
                self.deliver(now)
            except Exception as exc:  # noqa: BLE001 - delivery errors cannot stall ingestion
                LOG.warning("Telegram outbox paused (%s)", type(exc).__name__)
            stop.wait(1.5)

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
            token = uid()
            first.claim, first.state, first.due_at = token, "sending", now + DELIVERY_LEASE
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
                    or event.payload.get("text", "").startswith(
                        ("Processing completed", "Source extraction saved")
                    )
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
            destination = active[0].payload
            receipt_id, section = destination.get("receipt_id"), destination.get("section")
            buttons = (("Open Workspace", app_url(self.settings, section="Overview")),)
            if receipt_id or section:
                label = destination.get("receipt_label") or (
                    "View Receipt" if receipt_id else f"Open {section}"
                )
                buttons = ((label, app_url(self.settings, receipt_id=receipt_id, section=section)), *buttons)
            failure = None
            try:
                self.transport.deliver(
                    Reply(
                        binding.chat_id,
                        destination["text"],
                        buttons=buttons,
                        html=destination.get("html", False),
                    )
                )
            except TelegramDeliveryError as exc:
                failure = exc
                LOG.warning(
                    "Telegram outbox send failed (%s, attempt %d)", exc.reason, active[0].attempts + 1
                )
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
