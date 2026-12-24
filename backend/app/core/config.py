from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "StockPilot AI"
    environment: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    database_url: str = ""

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    session_cookie_name: str = ""
    csrf_cookie_name: str = "stockpilot_csrf"
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str = ""
    session_ttl_hours: int = 12
    remember_me_ttl_days: int = 30

    # Login rate limiting and temporary account lockout (G-01)
    login_max_failed_attempts: int = Field(default=5, ge=1, le=100)
    login_account_window_minutes: int = Field(default=15, ge=1, le=1440)
    login_account_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    login_ip_max_failed_attempts: int = Field(default=20, ge=1, le=1000)
    login_ip_window_minutes: int = Field(default=15, ge=1, le=1440)
    login_trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    # Email delivery, invitations, and password reset (G-04)
    frontend_base_url: str = "http://127.0.0.1:5173"
    smtp_enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_use_ssl: bool = False
    smtp_from_email: str = "no-reply@stockpilot-dev.com"
    smtp_from_name: str = "StockPilot AI"
    invitation_ttl_hours: int = Field(default=72, ge=1, le=720)
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=240)
    password_reset_max_requests: int = Field(default=5, ge=1, le=100)
    password_reset_window_minutes: int = Field(default=15, ge=1, le=1440)

    # AI RAG internal service integration (Phase E)
    ai_service_url: str = "http://127.0.0.1:8090"
    ai_internal_token: str = ""
    ai_request_timeout_seconds: int = Field(default=30, ge=1, le=120)

    # Knowledge document storage (local filesystem in dev, private GCS in prod)
    document_storage_backend: Literal["local", "gcs"] = "local"
    document_storage_gcs_bucket: str = ""
    document_storage_gcs_prefix: str = "knowledge-base"

    # Controlled initial seed values (provided via environment, never hardcoded secrets)
    seed_company_name: str = "Northstar Logistics"
    seed_company_slug: str = "northstar-logistics"
    seed_admin_email: str = ""
    seed_admin_full_name: str = "System Administrator"
    seed_admin_password: str = ""

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str | None) -> str:
        if not value:
            return ""
        url = str(value).strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @model_validator(mode="after")
    def apply_environment_defaults(self) -> "Settings":
        # Firebase Hosting rewrites only forward a cookie literally named "__session".
        if not self.session_cookie_name.strip():
            self.session_cookie_name = (
                "__session" if self.environment == "production" else "stockpilot_session"
            )
        if self.cookie_secure is None:
            self.cookie_secure = self.environment == "production"
        elif self.environment == "production" and not self.cookie_secure:
            self.cookie_secure = True
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def normalized_cookie_domain(self) -> str | None:
        return self.cookie_domain.strip() or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
