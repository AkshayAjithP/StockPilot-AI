use std::path::PathBuf;

use stockpilot_ai_service::{
    config::AppConfig,
    db,
    ingest::pipeline::{IngestRequest, ingest_pdf_bytes},
    openrouter::OpenRouterEmbedder,
};
use tracing::{error, info};

fn arg_value(args: &[String], flag: &str) -> Option<String> {
    args.windows(2)
        .find(|w| w[0] == flag)
        .map(|w| w[1].clone())
}

#[tokio::main]
async fn main() {
    let _ = dotenvy::dotenv();
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "stockpilot_ai_service=info".into()),
        )
        .json()
        .init();

    let args: Vec<String> = std::env::args().collect();
    let file = PathBuf::from(
        arg_value(&args, "--file")
            .unwrap_or_else(|| "../docs/knowledge-base/01-stockpilot-system-overview.pdf".to_string()),
    );
    let doc_id = arg_value(&args, "--doc-id").unwrap_or_else(|| "SP-KB-01".to_string());
    let title = arg_value(&args, "--title")
        .unwrap_or_else(|| "StockPilot System Overview".to_string());
    let version = arg_value(&args, "--version").unwrap_or_else(|| "1.0".to_string());
    let scope = arg_value(&args, "--scope").unwrap_or_else(|| "GLOBAL".to_string());
    let force = args.iter().any(|a| a == "--force");

    let config = match AppConfig::from_env() {
        Ok(c) => c,
        Err(e) => {
            error!(error = %e, "Invalid configuration");
            std::process::exit(1);
        }
    };

    let api_key = match config.openrouter_api_key.clone() {
        Some(k) => k,
        None => {
            error!("OPENROUTER_API_KEY is required for live PDF ingestion");
            std::process::exit(1);
        }
    };

    let pdf_bytes = match std::fs::read(&file) {
        Ok(b) => b,
        Err(e) => {
            error!(path = %file.display(), error = %e, "Failed to read PDF file");
            std::process::exit(1);
        }
    };

    let pool = match db::connect_pool(&config.database_url).await {
        Ok(p) => p,
        Err(e) => {
            error!(error = %e, "Failed to connect to PostgreSQL");
            std::process::exit(1);
        }
    };

    let embedder = match OpenRouterEmbedder::new(
        config.openrouter_base_url.clone(),
        api_key,
        config.embedding_model.clone(),
        config.embedding_dim,
        config.request_timeout_secs,
    ) {
        Ok(e) => e,
        Err(e) => {
            error!(error = %e, "Failed to initialize OpenRouter embedder");
            std::process::exit(1);
        }
    };

    let source_filename = file
        .file_name()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "unknown.pdf".to_string());

    let req = IngestRequest {
        document_code: doc_id,
        title,
        version,
        scope,
        source_filename,
        force,
    };

    match ingest_pdf_bytes(&pool, &embedder, &req, &pdf_bytes).await {
        Ok(report) => {
            info!(?report, "Ingestion complete");
            println!("{}", serde_json::to_string_pretty(&report).unwrap());
        }
        Err(e) => {
            error!(error = %e, "Ingestion failed");
            std::process::exit(1);
        }
    }
}
