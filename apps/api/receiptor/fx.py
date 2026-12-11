import json
import time
from datetime import date
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import select

from .db import Database, FXAttempt, FXRow, timestamp, uid
from .finance import rounded
from .schema import exponent, iso_date, number

URL = "https://api.frankfurter.dev/v2/rate"
RETRY_DELAYS = (10, 30, 120)


def serial(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return [serial(item) for item in value]
    if isinstance(value, dict):
        return {key: serial(item) for key, item in value.items()}
    return value


def validate_rate(body: dict, base: str, quote: str, requested: str, stale: int) -> dict:
    observation = iso_date(body.get("date"))
    requested_date = iso_date(requested)
    if (
        body.get("base") != base
        or body.get("quote") != quote
        or not observation
        or not requested_date
        or not 0 <= (requested_date - observation).days <= stale
    ):
        raise ValueError("Invalid historical observation")
    raw = body.get("rate")
    if not isinstance(raw, (str, Decimal, int)) or isinstance(raw, bool):
        raise TypeError("Invalid rate type")
    rate = Decimal(raw)
    if not rate.is_finite() or not 0 < rate < 1e12 or rate.as_tuple().exponent < -24:
        raise ValueError("Invalid historical rate")
    providers = body.get("providers")
    return {
        "base": base,
        "quote": quote,
        "requested_date": requested,
        "observed_date": observation.isoformat(),
        "rate": format(rate, "f"),
        "source": "Frankfurter v2",
        "providers": serial(providers) if isinstance(providers, list) else [],
        "fetched_at": timestamp(),
    }


def fx_key(base: str, quote: str, requested: str) -> str:
    return f"{base}:{quote}:{requested}"


def resolve_fx(db: Database, base: str, quote: str, requested: str, stale: int) -> dict | None:
    if exponent(base) is None or exponent(quote) is None or not iso_date(requested):
        return None
    if base == quote:
        return identity(base, requested)
    key = fx_key(base, quote, requested)
    if requested > date.today().isoformat():
        return None
    with db.session(write=True) as session:
        row = session.scalar(select(FXRow).where(FXRow.cache_key == key))
        if row:
            return row.observation
        session.execute(
            db.insert(FXAttempt)
            .values(cache_key=key, attempts=0, next_at=0)
            .on_conflict_do_nothing(index_elements=[FXAttempt.cache_key])
        )
        attempt = session.scalar(select(FXAttempt).where(FXAttempt.cache_key == key).with_for_update())
        now = int(time.time())
        if attempt.next_at > now or attempt.attempts >= len(RETRY_DELAYS):
            return None
        attempt.next_at = now + RETRY_DELAYS[attempt.attempts]
        attempt.attempts += 1
    try:
        response = httpx.get(
            f"{URL}/{base}/{quote}",
            params={"date": requested, "expand": "providers"},
            timeout=5,
            follow_redirects=False,
        )
        response.raise_for_status()
        data = json.loads(response.content, parse_float=Decimal)
        result = validate_rate(data, base, quote, requested, stale)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, InvalidOperation):
        return None
    with db.session(write=True) as session:
        result["id"] = uid()
        session.execute(
            db.insert(FXRow)
            .values(id=result["id"], cache_key=key, observation=result)
            .on_conflict_do_nothing(index_elements=[FXRow.cache_key])
        )
        return session.scalar(select(FXRow).where(FXRow.cache_key == key)).observation


def identity(code: str, requested: str) -> dict:
    return {
        "id": f"identity:{code}:{requested}",
        "base": code,
        "quote": code,
        "requested_date": requested,
        "observed_date": requested,
        "rate": "1",
        "source": "identity",
        "providers": [],
        "fetched_at": None,
    }


def convert(total: str, fx: dict) -> str:
    return rounded(number(total) * Decimal(fx["rate"]), fx["quote"])
