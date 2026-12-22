from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

import os
from urllib.parse import urlparse

from app.core.config import get_settings
from app.db.base import Base
from app import models  # noqa: F401 - register models with Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

_LOCAL_DB_HOSTS = {"127.0.0.1", "localhost", "::1", "postgres", "host.docker.internal"}


def _assert_safe_migration_target(url: str, environment: str) -> None:
    """Prevent accidental execution of local migrations against remote/production DBs."""
    parsed = urlparse(url)
    if parsed.scheme.startswith("sqlite"):
        return
    host = (parsed.hostname or "").strip().lower()
    allow_remote = os.getenv("ALLOW_REMOTE_MIGRATIONS", "").strip().lower() in {"1", "true", "yes"}
    if host not in _LOCAL_DB_HOSTS and not allow_remote:
        raise RuntimeError(
            f"Refusing to run Alembic migrations against non-local host '{host or 'unknown'}' "
            f"(environment={environment}). Set ALLOW_REMOTE_MIGRATIONS=true explicitly if this is intentional."
        )


def get_database_url() -> str:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set it in backend/.env or environment variables before running Alembic."
        )
    _assert_safe_migration_target(settings.database_url, settings.environment)
    return settings.database_url


def run_migrations_offline() -> None:
    url = get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_database_url()

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
