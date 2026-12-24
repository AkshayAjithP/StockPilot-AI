use std::net::SocketAddr;

use stockpilot_ai_service::{AppState, build_router, config::AppConfig, db};
use tokio::net::TcpListener;
use tracing::{error, info};

#[tokio::main]
async fn main() {
    let _ = dotenvy::dotenv();

    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "stockpilot_ai_service=info,tower_http=info".into()),
        )
        .json()
        .init();

    let config = match AppConfig::from_env() {
        Ok(cfg) => cfg,
        Err(err) => {
            error!(error = %err, "Failed to load AI service configuration");
            std::process::exit(1);
        }
    };

    info!(?config, "Starting StockPilot AI Service (Phase B foundation)");

    let pool = match db::connect_pool(&config.database_url).await {
        Ok(pool) => {
            info!("Connected to PostgreSQL");
            Some(pool)
        }
        Err(err) => {
            error!(error = %err, "Failed to connect to PostgreSQL");
            std::process::exit(1);
        }
    };

    let addr: SocketAddr = format!("{}:{}", config.host, config.port)
        .parse()
        .expect("valid AI_SERVICE_HOST:AI_SERVICE_PORT");

    let app = build_router(AppState { config, pool });
    let listener = TcpListener::bind(addr)
        .await
        .expect("failed to bind TCP listener");
    info!(%addr, "Listening for internal backend requests only");

    axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await
        .expect("server exited unexpectedly");
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    info!("Shutdown signal received");
}
