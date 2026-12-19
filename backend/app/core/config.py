from functools import lru_cache
from typing import Literal

from pydantic import field_validator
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

    session_cookie_name: str = "stockpilot_session"
    csrf_cookie_name: str = "stockpilot_csrf"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str = ""
    session_ttl_hours: int = 12
    remember_me_ttl_days: int = 30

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

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def normalized_cookie_domain(self) -> str | None:
        return self.cookie_domain.strip() or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
