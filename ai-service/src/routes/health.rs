use axum::{Json, extract::State, http::StatusCode, response::IntoResponse};
use serde::Serialize;

use crate::{AppState, config::SUPPORTED_INITIAL_SCOPE, db};

#[derive(Serialize)]
pub struct HealthResponse {
    pub status: &'static str,
    pub service: &'static str,
    pub database: &'static str,
    pub pgvector_version: Option<String>,
    pub rag_tables_ready: bool,
}

#[derive(Serialize)]
pub struct InternalStatusResponse {
    pub service: &'static str,
    pub version: &'static str,
    pub environment: String,
    pub supported_scopes: Vec<&'static str>,
    pub embedding_model: String,
    pub embedding_dim: usize,
    pub chat_model: String,
    pub rag_top_k: usize,
    pub openrouter_configured: bool,
}

pub async fn health_check(State(state): State<AppState>) -> impl IntoResponse {
    match &state.pool {
        Some(pool) => {
            let h = db::check_db_health(pool).await;
            let code = if h.connected {
                StatusCode::OK
            } else {
                StatusCode::SERVICE_UNAVAILABLE
            };
            (
                code,
                Json(HealthResponse {
                    status: if h.connected { "ok" } else { "degraded" },
                    service: "stockpilot-ai-service",
                    database: if h.connected {
                        "connected"
                    } else {
                        "disconnected"
                    },
                    pgvector_version: h.pgvector_version,
                    rag_tables_ready: h.tables_ready,
                }),
            )
        }
        None => (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(HealthResponse {
                status: "degraded",
                service: "stockpilot-ai-service",
                database: "unconfigured",
                pgvector_version: None,
                rag_tables_ready: false,
            }),
        ),
    }
}

pub async fn internal_status(State(state): State<AppState>) -> Json<InternalStatusResponse> {
    Json(InternalStatusResponse {
        service: "stockpilot-ai-service",
        version: env!("CARGO_PKG_VERSION"),
        environment: state.config.environment.clone(),
        supported_scopes: vec![SUPPORTED_INITIAL_SCOPE],
        embedding_model: state.config.embedding_model.clone(),
        embedding_dim: state.config.embedding_dim,
        chat_model: state.config.chat_model.clone(),
        rag_top_k: state.config.rag_top_k,
        openrouter_configured: state.config.openrouter_api_key.is_some(),
    })
}
