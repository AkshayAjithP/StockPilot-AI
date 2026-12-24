use std::env;

use thiserror::Error;

/// Valid knowledge scopes. Phase 1 enforces `GLOBAL` only in APIs;
/// `TENANT` and `USER` remain extensible in the schema and config.
pub const SUPPORTED_INITIAL_SCOPE: &str = "GLOBAL";

#[derive(Debug, Error)]
pub enum ConfigError {
    #[error("Missing required environment variable: {0}")]
    Missing(&'static str),
    #[error("Invalid value for environment variable {0}: {1}")]
    Invalid(&'static str, String),
}

#[derive(Clone)]
pub struct AppConfig {
    pub host: String,
    pub port: u16,
    pub environment: String,
    pub database_url: String,
    pub internal_service_token: String,
    pub openrouter_base_url: String,
    pub openrouter_api_key: Option<String>,
    pub embedding_model: String,
    pub embedding_dim: usize,
    pub chat_model: String,
    pub rag_top_k: usize,
    pub rag_min_similarity: f32,
    pub rag_candidate_k: usize,
    pub rag_lexical_sim_floor: f32,
    pub rag_lexical_min_rank: f32,
    pub rag_rrf_k: f32,
    pub rag_max_context_chars: usize,
    pub request_timeout_secs: u64,
}

impl std::fmt::Debug for AppConfig {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        // Never print secrets in logs or debug output
        f.debug_struct("AppConfig")
            .field("host", &self.host)
            .field("port", &self.port)
            .field("environment", &self.environment)
            .field("database_url", &"[REDACTED]")
            .field("internal_service_token", &"[REDACTED]")
            .field("openrouter_base_url", &self.openrouter_base_url)
            .field(
                "openrouter_api_key",
                &if self.openrouter_api_key.is_some() {
                    "[SET]"
                } else {
                    "[UNSET]"
                },
            )
            .field("embedding_model", &self.embedding_model)
            .field("embedding_dim", &self.embedding_dim)
            .field("chat_model", &self.chat_model)
            .field("rag_top_k", &self.rag_top_k)
            .field("rag_min_similarity", &self.rag_min_similarity)
            .field("rag_candidate_k", &self.rag_candidate_k)
            .field("rag_lexical_sim_floor", &self.rag_lexical_sim_floor)
            .field("rag_lexical_min_rank", &self.rag_lexical_min_rank)
            .field("rag_rrf_k", &self.rag_rrf_k)
            .field("rag_max_context_chars", &self.rag_max_context_chars)
            .field("request_timeout_secs", &self.request_timeout_secs)
            .finish()
    }
}

impl AppConfig {
    pub fn from_env() -> Result<Self, ConfigError> {
        Self::from_lookup(|k| env::var(k).ok())
    }

    pub fn from_lookup<F>(get: F) -> Result<Self, ConfigError>
    where
        F: Fn(&str) -> Option<String>,
    {
        let environment = get("ENVIRONMENT")
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| "development".to_string());

        let host = get("AI_SERVICE_HOST")
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| "127.0.0.1".to_string());

        // Port precedence: AI_SERVICE_PORT -> PORT (Cloud Run) -> 8090
        let port = match get("AI_SERVICE_PORT").filter(|v| !v.trim().is_empty()) {
            Some(raw) => raw
                .trim()
                .parse::<u16>()
                .map_err(|_| ConfigError::Invalid("AI_SERVICE_PORT", raw))?,
            None => match get("PORT").filter(|v| !v.trim().is_empty()) {
                Some(raw) => raw
                    .trim()
                    .parse::<u16>()
                    .map_err(|_| ConfigError::Invalid("PORT", raw))?,
                None => 8090,
            },
        };

        let database_url = get("DATABASE_URL")
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty())
            .ok_or(ConfigError::Missing("DATABASE_URL"))?;

        let internal_service_token = get("AI_INTERNAL_TOKEN")
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty())
            .ok_or(ConfigError::Missing("AI_INTERNAL_TOKEN"))?;

        if internal_service_token.len() < 16 {
            return Err(ConfigError::Invalid(
                "AI_INTERNAL_TOKEN",
                "must be at least 16 characters".to_string(),
            ));
        }

        let openrouter_base_url = get("OPENROUTER_BASE_URL")
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| "https://openrouter.ai/api/v1".to_string());

        let openrouter_api_key = get("OPENROUTER_API_KEY")
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty());

        let embedding_model = get("RAG_EMBEDDING_MODEL")
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| "openai/text-embedding-3-small".to_string());

        let embedding_dim = match get("RAG_EMBEDDING_DIM") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<usize>()
                .ok()
                .filter(|&d| d > 0 && d <= 2000)
                .ok_or_else(|| ConfigError::Invalid("RAG_EMBEDDING_DIM", raw))?,
            _ => 1536,
        };

        let chat_model = get("RAG_CHAT_MODEL")
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| "openai/gpt-4o-mini".to_string());

        let rag_top_k = match get("RAG_TOP_K") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<usize>()
                .ok()
                .filter(|&k| k >= 1 && k <= 20)
                .ok_or_else(|| ConfigError::Invalid("RAG_TOP_K", raw))?,
            _ => 6,
        };

        let rag_min_similarity = match get("RAG_MIN_SIMILARITY") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<f32>()
                .ok()
                .filter(|&s| (0.0..=1.0).contains(&s))
                .ok_or_else(|| ConfigError::Invalid("RAG_MIN_SIMILARITY", raw))?,
            _ => 0.35,
        };

        let rag_candidate_k = match get("RAG_CANDIDATE_K") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<usize>()
                .ok()
                .filter(|&k| k >= 6 && k <= 100)
                .ok_or_else(|| ConfigError::Invalid("RAG_CANDIDATE_K", raw))?,
            _ => 24,
        };

        let rag_lexical_sim_floor = match get("RAG_LEXICAL_SIM_FLOOR") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<f32>()
                .ok()
                .filter(|&s| (0.0..=1.0).contains(&s))
                .ok_or_else(|| ConfigError::Invalid("RAG_LEXICAL_SIM_FLOOR", raw))?,
            _ => 0.20,
        };

        let rag_lexical_min_rank = match get("RAG_LEXICAL_MIN_RANK") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<f32>()
                .ok()
                .filter(|&s| (0.0..=1.0).contains(&s))
                .ok_or_else(|| ConfigError::Invalid("RAG_LEXICAL_MIN_RANK", raw))?,
            _ => 0.08,
        };

        let rag_rrf_k = match get("RAG_RRF_K") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<f32>()
                .ok()
                .filter(|&k| (1.0..=200.0).contains(&k))
                .ok_or_else(|| ConfigError::Invalid("RAG_RRF_K", raw))?,
            _ => 60.0,
        };

        let rag_max_context_chars = match get("RAG_MAX_CONTEXT_CHARS") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<usize>()
                .ok()
                .filter(|&c| c >= 1000 && c <= 60000)
                .ok_or_else(|| ConfigError::Invalid("RAG_MAX_CONTEXT_CHARS", raw))?,
            _ => 12000,
        };

        let request_timeout_secs = match get("AI_REQUEST_TIMEOUT_SECONDS") {
            Some(raw) if !raw.trim().is_empty() => raw
                .trim()
                .parse::<u64>()
                .ok()
                .filter(|&t| t >= 1 && t <= 120)
                .ok_or_else(|| ConfigError::Invalid("AI_REQUEST_TIMEOUT_SECONDS", raw))?,
            _ => 30,
        };

        Ok(Self {
            host,
            port,
            environment,
            database_url,
            internal_service_token,
            openrouter_base_url,
            openrouter_api_key,
            embedding_model,
            embedding_dim,
            chat_model,
            rag_top_k,
            rag_min_similarity,
            rag_candidate_k,
            rag_lexical_sim_floor,
            rag_lexical_min_rank,
            rag_rrf_k,
            rag_max_context_chars,
            request_timeout_secs,
        })
    }
}
