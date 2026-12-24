use axum::{
    Json,
    extract::{Request, State},
    http::StatusCode,
    middleware::Next,
    response::{IntoResponse, Response},
};
use serde_json::json;
use subtle::ConstantTimeEq;

use crate::AppState;

pub const INTERNAL_TOKEN_HEADER: &str = "x-internal-service-token";

/// Constant-time verification of the internal backend-to-Rust shared secret.
pub fn verify_internal_token(provided: &str, expected: &str) -> bool {
    let a = provided.as_bytes();
    let b = expected.as_bytes();
    if a.len() != b.len() {
        return false;
    }
    bool::from(a.ct_eq(b))
}

/// Axum middleware protecting all `/internal/v1/*` endpoints.
///
/// The Rust RAG service is never an end-user authentication system; FastAPI
/// remains the sole authority for session cookies, CSRF, RBAC, and tenant scope.
pub async fn require_internal_token(
    State(state): State<AppState>,
    req: Request,
    next: Next,
) -> Response {
    let provided = req
        .headers()
        .get(INTERNAL_TOKEN_HEADER)
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");

    if provided.is_empty()
        || !verify_internal_token(provided, &state.config.internal_service_token)
    {
        return (
            StatusCode::UNAUTHORIZED,
            Json(json!({ "detail": "Invalid or missing internal service token." })),
        )
            .into_response();
    }

    next.run(req).await
}
