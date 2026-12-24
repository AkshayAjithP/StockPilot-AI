pub mod auth;
pub mod config;
pub mod db;
pub mod ingest;
pub mod openrouter;
pub mod rag;
pub mod routes;

use std::time::Duration;

use axum::{
    Router, middleware,
    routing::{get, post},
};
use sqlx::PgPool;
use tower_http::{timeout::TimeoutLayer, trace::TraceLayer};

use crate::config::AppConfig;

#[derive(Clone)]
pub struct AppState {
    pub config: AppConfig,
    pub pool: Option<PgPool>,
}

/// Build the Axum router.
///
/// - `GET /health` is public for container liveness/readiness probes.
/// - All `/internal/v1/*` routes require a valid `X-Internal-Service-Token`
///   verified in constant time. The service must never be exposed directly to browsers.
pub fn build_router(state: AppState) -> Router {
    let internal_routes = Router::new()
        .route("/status", get(routes::health::internal_status))
        .route("/documents", get(routes::documents::list_documents))
        .route("/ask", post(routes::ask::ask_endpoint))
        .route_layer(middleware::from_fn_with_state(
            state.clone(),
            auth::require_internal_token,
        ));

    Router::new()
        .route("/health", get(routes::health::health_check))
        .nest("/internal/v1", internal_routes)
        .layer(TraceLayer::new_for_http())
        .layer(TimeoutLayer::with_status_code(
            axum::http::StatusCode::GATEWAY_TIMEOUT,
            Duration::from_secs(state.config.request_timeout_secs),
        ))
        .with_state(state)
}
