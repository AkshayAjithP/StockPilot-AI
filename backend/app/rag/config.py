"""Python RAG settings, kept apart from the main `Settings`.

They load on first use, so a missing or invalid value disables only Python RAG
and can never stop the backend from starting.
"""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

from app.rag.errors import RagUnavailableError
from app.rag.text import to_f32

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class _EnabledFlag(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    py_rag_enabled: bool = False


class _RagEnv(BaseSettings):
    """Same names, defaults and ranges as `ai-service/src/config.rs`."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    py_rag_database_url: SecretStr
    python_openrouter_api_key: SecretStr
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    rag_embedding_model: str = Field(default="openai/text-embedding-3-small", min_length=1)
    rag_embedding_dim: int = Field(default=1536, ge=1, le=2000)
    rag_chat_model: str = Field(default="openai/gpt-4o-mini", min_length=1)
    rag_top_k: int = Field(default=6, ge=1, le=20)
    rag_candidate_k: int = Field(default=24, ge=6, le=100)
    rag_min_similarity: float = Field(default=0.35, ge=0, le=1)
    rag_lexical_sim_floor: float = Field(default=0.20, ge=0, le=1)
    rag_lexical_min_rank: float = Field(default=0.08, ge=0, le=1)
    rag_rrf_k: float = Field(default=60.0, ge=1, le=200)
    rag_max_context_chars: int = Field(default=12000, ge=1000, le=60000)

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("py_rag_database_url")
    @classmethod
    def _postgres_only(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        for prefix in ("postgres://", "postgresql://"):
            if raw.startswith(prefix):
                raw = "postgresql+psycopg://" + raw[len(prefix) :]
        try:
            url = make_url(raw)
        except Exception:
            raise ValueError("not a database URL") from None
        if url.drivername != "postgresql+psycopg" or not url.username:
            raise ValueError("must be a PostgreSQL URL with a user")
        return SecretStr(raw)

    @field_validator("python_openrouter_api_key")
    @classmethod
    def _header_safe(cls, value: SecretStr) -> SecretStr:
        # http.client repeats an invalid header value, and so the key, in its error.
        raw = value.get_secret_value()
        if not raw or not all("!" <= char <= "~" for char in raw):
            raise ValueError("must be printable text without spaces")
        return value

    @field_validator("openrouter_base_url")
    @classmethod
    def _https_only(cls, value: str) -> str:
        parts = urlsplit(value)
        if not parts.hostname or parts.query or parts.fragment or parts.username:
            raise ValueError("not a valid base URL")
        parts.port  # noqa: B018 - raises ValueError when the port is invalid
        local_http = parts.scheme == "http" and parts.hostname in _LOCAL_HOSTS
        if parts.scheme != "https" and not local_http:
            raise ValueError("must use https")
        return value.rstrip("/")


@dataclass(frozen=True)
class RetrievalConfig:
    top_k: int = 6
    candidate_k: int = 24
    dense_min_similarity: float = to_f32(0.35)
    lexical_sim_floor: float = to_f32(0.20)
    lexical_min_rank: float = to_f32(0.08)
    rrf_k: float = 60.0
    max_context_chars: int = 12000


@dataclass(frozen=True)
class RagConfig:
    database_url: str = field(repr=False)
    openrouter_api_key: str = field(repr=False)
    openrouter_base_url: str
    embedding_model: str
    embedding_dim: int
    chat_model: str
    retrieval: RetrievalConfig

    @property
    def secrets(self) -> list[str]:
        """Values that must never reach a log."""
        return [self.openrouter_api_key, make_url(self.database_url).password or ""]


def _invalid(exc: ValidationError) -> RagUnavailableError:
    # Names only: pydantic's own message can repeat the value, which may be a secret.
    names = sorted({str(error["loc"][0]).upper() for error in exc.errors() if error["loc"]})
    return RagUnavailableError("invalid_settings: " + ", ".join(names))


def load_config() -> RagConfig:
    """Read the settings. Raises `RagUnavailableError` when disabled or unusable."""
    try:
        enabled = _EnabledFlag().py_rag_enabled
    except ValidationError as exc:
        raise _invalid(exc) from None
    if not enabled:
        raise RagUnavailableError("disabled")
    try:
        env = _RagEnv()
    except ValidationError as exc:
        raise _invalid(exc) from None
    return RagConfig(
        database_url=env.py_rag_database_url.get_secret_value(),
        openrouter_api_key=env.python_openrouter_api_key.get_secret_value(),
        openrouter_base_url=env.openrouter_base_url,
        embedding_model=env.rag_embedding_model,
        embedding_dim=env.rag_embedding_dim,
        chat_model=env.rag_chat_model,
        retrieval=RetrievalConfig(
            top_k=env.rag_top_k,
            candidate_k=env.rag_candidate_k,
            dense_min_similarity=to_f32(env.rag_min_similarity),
            lexical_sim_floor=to_f32(env.rag_lexical_sim_floor),
            lexical_min_rank=to_f32(env.rag_lexical_min_rank),
            rrf_k=to_f32(env.rag_rrf_k),
            max_context_chars=env.rag_max_context_chars,
        ),
    )
