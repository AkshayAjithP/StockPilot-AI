use axum::{Json, extract::State, http::StatusCode, response::IntoResponse};
use serde::Deserialize;

use crate::{
    AppState,
    openrouter::{OpenRouterChatClient, OpenRouterEmbedder},
    rag::{
        retriever::RetrievalConfig,
        service::{RagError, answer_question_with_config},
    },
};

#[derive(Debug, Deserialize)]
pub struct AskRequest {
    pub question: String,
    pub top_k: Option<usize>,
}

/// Internal-only RAG question-answering endpoint.
/// Protected by `X-Internal-Service-Token`; FastAPI owns end-user auth, CSRF, and RBAC.
pub async fn ask_endpoint(
    State(state): State<AppState>,
    Json(payload): Json<AskRequest>,
) -> impl IntoResponse {
    let Some(pool) = &state.pool else {
        return (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(serde_json::json!({ "detail": "Database is not configured." })),
        )
            .into_response();
    };

    let Some(api_key) = state.config.openrouter_api_key.clone() else {
        return (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(serde_json::json!({ "detail": "OPENROUTER_API_KEY is not configured." })),
        )
            .into_response();
    };

    let embedder = match OpenRouterEmbedder::new(
        state.config.openrouter_base_url.clone(),
        api_key.clone(),
        state.config.embedding_model.clone(),
        state.config.embedding_dim,
        state.config.request_timeout_secs,
    ) {
        Ok(e) => e,
        Err(e) => {
            return (
                StatusCode::BAD_GATEWAY,
                Json(serde_json::json!({ "detail": e.to_string() })),
            )
                .into_response();
        }
    };

    let chat = match OpenRouterChatClient::new(
        state.config.openrouter_base_url.clone(),
        api_key,
        state.config.chat_model.clone(),
        state.config.request_timeout_secs,
    ) {
        Ok(c) => c,
        Err(e) => {
            return (
                StatusCode::BAD_GATEWAY,
                Json(serde_json::json!({ "detail": e.to_string() })),
            )
                .into_response();
        }
    };

    let top_k = payload
        .top_k
        .unwrap_or(state.config.rag_top_k)
        .clamp(1, 20);

    let retrieval_cfg = RetrievalConfig {
        top_k,
        candidate_k: state.config.rag_candidate_k,
        dense_min_similarity: state.config.rag_min_similarity,
        lexical_sim_floor: state.config.rag_lexical_sim_floor,
        lexical_min_rank: state.config.rag_lexical_min_rank,
        rrf_k: state.config.rag_rrf_k,
        max_context_chars: state.config.rag_max_context_chars,
    };

    match answer_question_with_config(
        pool,
        &embedder,
        &chat,
        &payload.question,
        &retrieval_cfg,
    )
    .await
    {
        Ok(res) => (StatusCode::OK, Json(res)).into_response(),
        Err(RagError::EmptyQuestion | RagError::QuestionTooLong) => (
            StatusCode::BAD_REQUEST,
            Json(serde_json::json!({ "detail": "Invalid question." })),
        )
            .into_response(),
        Err(e) => (
            StatusCode::BAD_GATEWAY,
            Json(serde_json::json!({ "detail": e.to_string() })),
        )
            .into_response(),
    }
}
