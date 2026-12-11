import httpx

from .config import Settings


class PrivateStorage:
    def __init__(self, settings: Settings):
        self.root = settings.supabase_url.rstrip("/") + "/storage/v1"
        self.bucket = settings.supabase_receipts_bucket
        self.key = settings.supabase_service_role_key
        self.enabled = bool(settings.supabase_url and self.key)

    def headers(self) -> dict:
        secret = self.key.get_secret_value()
        return {"apikey": secret, "authorization": f"Bearer {secret}"}

    def put(self, key: str, data: bytes, mime: str):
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
