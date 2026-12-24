use std::collections::HashMap;

use axum::{
    body::Body,
    http::{Request, StatusCode},
};
use http_body_util::BodyExt;
use stockpilot_ai_service::{
    AppState,
    auth::{INTERNAL_TOKEN_HEADER, verify_internal_token},
    build_router,
    config::AppConfig,
    db::normalize_postgres_url,
};
use tower::ServiceExt;

fn test_config() -> AppConfig {
    let vars: HashMap<&str, &str> = HashMap::from([
        ("ENVIRONMENT", "test"),
        ("DATABASE_URL", "postgresql://user:pass@127.0.0.1:5433/db"),
        ("AI_INTERNAL_TOKEN", "super-secret-internal-token-12345"),
        ("RAG_EMBEDDING_MODEL", "openai/text-embedding-3-small"),
        ("RAG_EMBEDDING_DIM", "1536"),
    ]);
    AppConfig::from_lookup(|k| vars.get(k).map(|v| (*v).to_string())).expect("valid config")
}

#[test]
fn config_requires_database_url_and_strong_internal_token() {
    let missing_db = AppConfig::from_lookup(|_| None);
    assert!(missing_db.is_err());

    let short_token = AppConfig::from_lookup(|k| match k {
        "DATABASE_URL" => Some("postgresql://u:p@127.0.0.1:5433/db".to_string()),
        "AI_INTERNAL_TOKEN" => Some("short".to_string()),
        _ => None,
    });
    assert!(short_token.is_err());
}

#[test]
fn config_debug_redacts_secrets() {
    let cfg = test_config();
    let dbg = format!("{cfg:?}");
    assert!(!dbg.contains("super-secret-internal-token-12345"));
    assert!(!dbg.contains("user:pass"));
    assert!(dbg.contains("[REDACTED]"));
}

#[test]
fn config_port_precedence_and_host_default() {
    // 1. Default: host=127.0.0.1, port=8090
    let default_cfg = test_config();
    assert_eq!(default_cfg.host, "127.0.0.1");
    assert_eq!(default_cfg.port, 8090);

    // 2. Cloud Run PORT fallback when AI_SERVICE_PORT is unset
    let port_vars: HashMap<&str, &str> = HashMap::from([
        ("DATABASE_URL", "postgresql://u:p@127.0.0.1:5433/db"),
        ("AI_INTERNAL_TOKEN", "super-secret-internal-token-12345"),
        ("AI_SERVICE_HOST", "0.0.0.0"),
        ("PORT", "8080"),
    ]);
    let port_cfg = AppConfig::from_lookup(|k| port_vars.get(k).map(|v| (*v).to_string()))
        .expect("valid PORT config");
    assert_eq!(port_cfg.host, "0.0.0.0");
    assert_eq!(port_cfg.port, 8080);

    // 3. AI_SERVICE_PORT overrides PORT
    let override_vars: HashMap<&str, &str> = HashMap::from([
        ("DATABASE_URL", "postgresql://u:p@127.0.0.1:5433/db"),
        ("AI_INTERNAL_TOKEN", "super-secret-internal-token-12345"),
        ("AI_SERVICE_PORT", "9091"),
        ("PORT", "8080"),
    ]);
    let override_cfg = AppConfig::from_lookup(|k| override_vars.get(k).map(|v| (*v).to_string()))
        .expect("valid override config");
    assert_eq!(override_cfg.port, 9091);
}

#[test]
fn normalize_sqlalchemy_psycopg_url() {
    assert_eq!(
        normalize_postgres_url("postgresql+psycopg://u:p@host:5432/db"),
        "postgresql://u:p@host:5432/db"
    );
    assert_eq!(
        normalize_postgres_url("postgres://u:p@host:5432/db"),
        "postgresql://u:p@host:5432/db"
    );
}

#[test]
fn constant_time_token_check() {
    assert!(verify_internal_token("abc1234567890123", "abc1234567890123"));
    assert!(!verify_internal_token("abc1234567890124", "abc1234567890123"));
    assert!(!verify_internal_token("short", "abc1234567890123"));
}

#[tokio::test]
async fn health_endpoint_reports_unconfigured_without_pool() {
    let app = build_router(AppState {
        config: test_config(),
        pool: None,
    });
    let resp = app
        .oneshot(Request::builder().uri("/health").body(Body::empty()).unwrap())
        .await
        .unwrap();
    assert_eq!(resp.status(), StatusCode::SERVICE_UNAVAILABLE);
    let body = resp.into_body().collect().await.unwrap().to_bytes();
    let json: serde_json::Value = serde_json::from_slice(&body).unwrap();
    assert_eq!(json["service"], "stockpilot-ai-service");
    assert_eq!(json["database"], "unconfigured");
}

#[tokio::test]
async fn internal_status_rejects_missing_or_wrong_token() {
    let app = build_router(AppState {
        config: test_config(),
        pool: None,
    });

    let missing = app
        .clone()
        .oneshot(
            Request::builder()
                .uri("/internal/v1/status")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(missing.status(), StatusCode::UNAUTHORIZED);

    let wrong = app
        .oneshot(
            Request::builder()
                .uri("/internal/v1/status")
                .header(INTERNAL_TOKEN_HEADER, "wrong-token-value-12345")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(wrong.status(), StatusCode::UNAUTHORIZED);
}

#[tokio::test]
async fn internal_status_accepts_valid_token_and_reports_global_scope() {
    let app = build_router(AppState {
        config: test_config(),
        pool: None,
    });

    let ok = app
        .oneshot(
            Request::builder()
                .uri("/internal/v1/status")
                .header(INTERNAL_TOKEN_HEADER, "super-secret-internal-token-12345")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(ok.status(), StatusCode::OK);
    let body = ok.into_body().collect().await.unwrap().to_bytes();
    let json: serde_json::Value = serde_json::from_slice(&body).unwrap();
    assert_eq!(json["supported_scopes"], serde_json::json!(["GLOBAL"]));
    assert_eq!(json["embedding_model"], "openai/text-embedding-3-small");
    assert_eq!(json["embedding_dim"], 1536);
}
