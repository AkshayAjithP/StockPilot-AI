use axum::{Json, extract::State, http::StatusCode, response::IntoResponse};
use serde::Serialize;

use crate::AppState;

#[derive(Serialize)]
pub struct KnowledgeDocumentOut {
    pub document_code: String,
    pub title: String,
    pub version: String,
    pub scope: String,
    pub page_count: i32,
    pub chunk_count: i64,
    pub embedding_model: String,
    pub embedding_dim: i32,
}

/// List active GLOBAL knowledge documents (no internal DB IDs or vectors exposed).
pub async fn list_documents(State(state): State<AppState>) -> impl IntoResponse {
    let Some(pool) = &state.pool else {
        return (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(serde_json::json!({ "detail": "Database is not configured." })),
        )
            .into_response();
    };

    let rows: Result<Vec<(String, String, String, String, i32, String, i32, i64)>, sqlx::Error> =
        sqlx::query_as(
            "SELECT d.document_code, d.title, d.version, d.scope, d.page_count, \
                    d.embedding_model, d.embedding_dim, \
                    (SELECT count(*) FROM ai_knowledge_chunks c WHERE c.document_id = d.id) \
             FROM ai_knowledge_documents d \
             WHERE d.is_active = TRUE AND d.scope = 'GLOBAL' \
             ORDER BY d.document_code ASC",
        )
        .fetch_all(pool)
        .await;

    match rows {
        Ok(items) => {
            let docs: Vec<KnowledgeDocumentOut> = items
                .into_iter()
                .map(
                    |(
                        document_code,
                        title,
                        version,
                        scope,
                        page_count,
                        embedding_model,
                        embedding_dim,
                        chunk_count,
                    )| KnowledgeDocumentOut {
                        document_code,
                        title,
                        version,
                        scope,
                        page_count,
                        chunk_count,
                        embedding_model,
                        embedding_dim,
                    },
                )
                .collect();
            (StatusCode::OK, Json(serde_json::json!({ "documents": docs }))).into_response()
        }
        Err(_) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(serde_json::json!({ "detail": "Failed to list knowledge documents." })),
        )
            .into_response(),
    }
}
