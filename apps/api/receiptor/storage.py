import time
from threading import Lock

import httpx

from .config import Settings


class StorageUnavailable(RuntimeError):
    pass


class PrivateStorage:
    def __init__(self, settings: Settings):
        self.root = settings.supabase_url.rstrip("/") + "/storage/v1"
        self.bucket = settings.supabase_receipts_bucket
        self.key = settings.supabase_service_role_key
        self.enabled = bool(settings.supabase_url and self.key)
        self._privacy_lock = Lock()
        self._private_until = 0.0

    def headers(self) -> dict:
        secret = self.key.get_secret_value()
        if secret.startswith("sb_secret_"):
            return {"apikey": secret}
        return {"apikey": secret, "authorization": f"Bearer {secret}"}

    def assert_private(self):
        with self._privacy_lock:
            if time.monotonic() < self._private_until:
                return
            try:
                response = httpx.get(f"{self.root}/bucket/{self.bucket}", headers=self.headers(), timeout=5)
                bucket = response.raise_for_status().json()
            except (httpx.HTTPError, ValueError):
                raise StorageUnavailable("Private receipt storage is unavailable") from None
            if (
                not isinstance(bucket, dict)
                or bucket.get("id") != self.bucket
                or bucket.get("public") is not False
            ):
                raise StorageUnavailable("Receipt storage must use a private bucket")
            self._private_until = time.monotonic() + 60

    def put(self, key: str, data: bytes, mime: str):
        self.assert_private()
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            client.post(
                f"{self.root}/object/{self.bucket}/{key}",
                content=data,
                headers={**self.headers(), "content-type": mime, "x-upsert": "true"},
            ).raise_for_status()

    def get(self, key: str) -> bytes:
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            return (
                client.get(f"{self.root}/object/authenticated/{self.bucket}/{key}", headers=self.headers())
                .raise_for_status()
                .content
            )

    def remove(self, keys: list[str]):
        if self.enabled and keys:
            with httpx.Client(timeout=12, follow_redirects=False) as client:
                client.request(
                    "DELETE",
                    f"{self.root}/object/{self.bucket}",
                    json={"prefixes": keys},
                    headers=self.headers(),
                ).raise_for_status()
