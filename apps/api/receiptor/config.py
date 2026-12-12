from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

    database_url: str = f"sqlite:///{ROOT / '.receiptor' / 'local.sqlite3'}"
    frontend_origin: str = "http://localhost:3000"
    public_mode: bool = False
    ocr_languages: str = "eng+fra+jpn+hin"
    ocr_binary: str = "tesseract"
    max_upload_size_mb: int = Field(10, ge=1, le=10)
    max_files_per_batch: int = Field(10, ge=1, le=10)
    max_pdf_pages: int = Field(5, ge=1, le=5)
    max_global_source_bytes: int = Field(120_000_000, ge=30_000_000, le=150_000_000)
    max_global_documents: int = Field(300, ge=20, le=400)
    max_workspace_bytes: int = Field(30_000_000, ge=10_000_000)
    fx_max_stale_days: int = Field(7, ge=0, le=7)
    max_verification_attempts: int = Field(1, ge=0, le=1)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = ""
    groq_api_key: SecretStr | None = None
    groq_vision_model: str = ""
    groq_text_model: str = ""
    openrouter_api_key: SecretStr | None = None
    openrouter_vision_model: str = ""
    openrouter_text_model: str = ""
    ai_primary_provider: Literal["gemini", "groq", "openrouter"] = "gemini"
    ai_fallback_providers: str = "groq,openrouter"
    ai_free_tier_confirmed: bool = False
    ai_allow_paid_models: bool = False
    ai_global_daily_call_cap: int = Field(40, ge=0, le=500)
    ai_workspace_call_cap: int = Field(16, ge=0, le=100)
    supabase_url: str = ""
    supabase_auth_publishable_key: str = ""
    supabase_service_role_key: SecretStr | None = None
    supabase_receipts_bucket: str = Field("receipts", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    telegram_enabled: bool = False
    telegram_mode: Literal["polling", "webhook"] = "polling"
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str = Field("", pattern=r"^(?:[A-Za-z][A-Za-z0-9_]{4,31})?$")
    telegram_webhook_secret: SecretStr | None = None

    @field_validator("gemini_model", mode="before")
    @classmethod
    def normalize_gemini_model(cls, value):
        return value.strip().removeprefix("models/") if isinstance(value, str) else value

    @field_validator("supabase_url")
    @classmethod
    def normalize_supabase_url(cls, value):
        if not value:
            return value
        url = urlsplit(value.strip())
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or url.path.rstrip("/") not in ("", "/rest/v1", "/storage/v1")
            or url.query
            or url.fragment
        ):
            raise ValueError("SUPABASE_URL must point to the project origin")
        return f"{url.scheme}://{url.netloc}"

    @field_validator(
        "gemini_model",
        "groq_vision_model",
        "groq_text_model",
        "openrouter_vision_model",
        "openrouter_text_model",
    )
    @classmethod
    def validate_model_id(cls, value):
        value = value.strip()
        if value and any(
            not segment
            or segment in {".", ".."}
            or any(not (char.isascii() and (char.isalnum() or char in "_.~:-")) for char in segment)
            for segment in value.split("/")
        ):
            raise ValueError("Use a pinned provider model ID")
        return value

    @model_validator(mode="after")
    def validate_public_mode(self):
        if self.ai_allow_paid_models:
            raise ValueError("This release only supports free AI routes")
        if any(
            provider.strip() not in {"", "gemini", "groq", "openrouter"}
            for provider in self.ai_fallback_providers.split(",")
        ):
            raise ValueError("AI fallback providers must be gemini, groq or openrouter")
        if self.public_mode and (
            not self.database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://"))
            or not self.frontend_origin.startswith("https://")
            or not self.supabase_url.startswith("https://")
            or not self.supabase_service_role_key
        ):
            raise ValueError("Public mode requires PostgreSQL, private Supabase storage and an HTTPS origin")
        origin = urlsplit(self.frontend_origin)
        if (
            origin.scheme not in ("http", "https")
            or not origin.hostname
            or origin.username is not None
            or origin.path
            or origin.query
            or origin.fragment
            or "*" in self.frontend_origin
        ):
            raise ValueError("Set one explicit frontend origin")
        return self
