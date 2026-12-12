"""Run one local Telegram polling consumer beside the API service."""

import fcntl
import time

from .config import ROOT, Settings
from .db import Database
from .providers import ProviderPool
from .service import Service
from .storage import PrivateStorage
from .telegram import TelegramCapture, TelegramTransport, telegram_ready


def run(capture):
    offset = None
    cleanup_after = 0
    failures = 0
    while True:
        try:
            if time.monotonic() >= cleanup_after:
                capture.expire()
                cleanup_after = time.monotonic() + 3600
            params = {"timeout": 20, "limit": 10, "allowed_updates": ["message"]}
            if offset is not None:
                params["offset"] = offset
            updates = capture.transport.call("getUpdates", params, timeout=30) or []
            for update in updates:
                reply = capture.handle(update)
                offset = update["update_id"] + 1
                if reply:
                    try:
                        capture.transport.deliver(reply)
                    except RuntimeError:
                        print("A reply could not be delivered. The update was recorded.", flush=True)
            failures = 0
        except RuntimeError:
            failures += 1
            if failures >= 6:
                raise SystemExit("Telegram polling paused after repeated service errors") from None
            time.sleep(min(2**failures, 30))


def main():
    settings = Settings()
    if not telegram_ready(settings) or settings.telegram_mode != "polling":
        raise SystemExit("Enable and configure Telegram polling in the server environment")
    db = Database(settings)
    db.migrate()
    service = Service(settings, db, ProviderPool(settings, db), PrivateStorage(settings))
    directory = ROOT / ".receiptor"
    directory.mkdir(exist_ok=True, mode=0o700)
    with (directory / "telegram-poll.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("A local Telegram polling consumer is active") from None
        transport = TelegramTransport(settings.telegram_bot_token.get_secret_value())
        try:
            run(TelegramCapture(service, transport))
        finally:
            transport.http.close()


if __name__ == "__main__":
    main()
