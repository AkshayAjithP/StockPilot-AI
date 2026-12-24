use std::time::Duration;

use sqlx::{PgPool, postgres::PgPoolOptions};

/// Normalize `postgresql+psycopg://` URLs (used by Python SQLAlchemy) to
/// standard `postgresql://` for SQLx.
pub fn normalize_postgres_url(raw: &str) -> String {
    let trimmed = raw.trim();
    if let Some(rest) = trimmed.strip_prefix("postgresql+psycopg://") {
        format!("postgresql://{rest}")
    } else if let Some(rest) = trimmed.strip_prefix("postgres://") {
        format!("postgresql://{rest}")
    } else {
        trimmed.to_string()
    }
}

pub async fn connect_pool(database_url: &str) -> Result<PgPool, sqlx::Error> {
    let url = normalize_postgres_url(database_url);
    PgPoolOptions::new()
        .max_connections(5)
        .acquire_timeout(Duration::from_secs(10))
        .connect(&url)
        .await
}

#[derive(Debug, Clone)]
pub struct DbHealth {
    pub connected: bool,
    pub pgvector_version: Option<String>,
    pub tables_ready: bool,
}

pub async fn check_db_health(pool: &PgPool) -> DbHealth {
    let ok = sqlx::query_scalar::<_, i32>("SELECT 1")
        .fetch_one(pool)
        .await
        .is_ok();
    if !ok {
        return DbHealth {
            connected: false,
            pgvector_version: None,
            tables_ready: false,
        };
    }

    let pgvector_version = sqlx::query_scalar::<_, String>(
        "SELECT extversion FROM pg_extension WHERE extname = 'vector'",
    )
    .fetch_optional(pool)
    .await
    .ok()
    .flatten();

    let table_count = sqlx::query_scalar::<_, i64>(
        "SELECT count(*) FROM information_schema.tables \
         WHERE table_schema = 'public' \
           AND table_name IN ('ai_knowledge_documents', 'ai_knowledge_chunks')",
    )
    .fetch_one(pool)
    .await
    .unwrap_or(0);

    DbHealth {
        connected: true,
        pgvector_version,
        tables_ready: table_count == 2,
    }
}
