use std::time::Duration;

use async_trait::async_trait;
use reqwest::{Client, StatusCode};
use serde::{Deserialize, Serialize};
use thiserror::Error;
use tracing::warn;

pub const DEFAULT_EMBEDDING_BATCH_SIZE: usize = 32;
pub const DEFAULT_MAX_RETRIES: u32 = 3;

#[derive(Debug, Error)]
pub enum EmbeddingError {
    #[error("OPENROUTER_API_KEY is not configured")]
    MissingApiKey,
    #[error("Embedding HTTP request failed: {0}")]
    Http(String),
    #[error("Embedding API returned status {status}: {body}")]
    ApiStatus { status: u16, body: String },
    #[error("Embedding dimension mismatch: expected {expected}, got {actual}")]
    DimensionMismatch { expected: usize, actual: usize },
    #[error("Embedding count mismatch: expected {expected}, got {actual}")]
    CountMismatch { expected: usize, actual: usize },
}

#[derive(Debug, Error)]
pub enum ChatError {
    #[error("OPENROUTER_API_KEY is not configured")]
    MissingApiKey,
    #[error("Chat HTTP request failed: {0}")]
    Http(String),
    #[error("Chat API returned status {status}: {body}")]
    ApiStatus { status: u16, body: String },
    #[error("Chat API returned empty response")]
    EmptyResponse,
}

#[derive(Debug, Clone, Serialize)]
pub struct ChatMessage {
    pub role: String,
    pub content: String,
}

#[async_trait]
pub trait EmbeddingProvider: Send + Sync {
    fn model_name(&self) -> &str;
    fn expected_dim(&self) -> usize;
    async fn embed_batch(&self, texts: &[String]) -> Result<Vec<Vec<f32>>, EmbeddingError>;
}

#[async_trait]
pub trait ChatProvider: Send + Sync {
    fn model_name(&self) -> &str;
    async fn complete(&self, messages: &[ChatMessage]) -> Result<String, ChatError>;
}

#[derive(Serialize)]
struct OpenRouterEmbeddingRequest<'a> {
    model: &'a str,
    input: &'a [String],
    dimensions: usize,
}

#[derive(Deserialize)]
struct OpenRouterEmbeddingResponse {
    data: Vec<OpenRouterEmbeddingItem>,
}

#[derive(Deserialize)]
struct OpenRouterEmbeddingItem {
    index: usize,
    embedding: Vec<f32>,
}

#[derive(Clone)]
pub struct OpenRouterEmbedder {
    client: Client,
    base_url: String,
    api_key: String,
    model: String,
    dimensions: usize,
    batch_size: usize,
    max_retries: u32,
}

impl OpenRouterEmbedder {
    pub fn new(
        base_url: String,
        api_key: String,
        model: String,
        dimensions: usize,
        timeout_secs: u64,
    ) -> Result<Self, EmbeddingError> {
        if api_key.trim().is_empty() {
            return Err(EmbeddingError::MissingApiKey);
        }
        let client = Client::builder()
            .timeout(Duration::from_secs(timeout_secs))
            .build()
            .map_err(|e| EmbeddingError::Http(e.to_string()))?;

        Ok(Self {
            client,
            base_url: base_url.trim_end_matches('/').to_string(),
            api_key: api_key.trim().to_string(),
            model,
            dimensions,
            batch_size: DEFAULT_EMBEDDING_BATCH_SIZE,
            max_retries: DEFAULT_MAX_RETRIES,
        })
    }

    pub fn with_batch_size(mut self, batch_size: usize) -> Self {
        self.batch_size = batch_size.max(1);
        self
    }

    pub fn with_max_retries(mut self, max_retries: u32) -> Self {
        self.max_retries = max_retries;
        self
    }

    async fn call_single_batch(&self, batch: &[String]) -> Result<Vec<Vec<f32>>, EmbeddingError> {
        let url = format!("{}/embeddings", self.base_url);
        let payload = OpenRouterEmbeddingRequest {
            model: &self.model,
            input: batch,
            dimensions: self.dimensions,
        };

        let mut last_err: Option<EmbeddingError> = None;

        for attempt in 0..=self.max_retries {
            let resp = self
                .client
                .post(&url)
                .bearer_auth(&self.api_key)
                .header("X-Title", "StockPilot AI")
                .json(&payload)
                .send()
                .await;

            match resp {
                Ok(r) => {
                    let status = r.status();
                    if status.is_success() {
                        let parsed: OpenRouterEmbeddingResponse =
                            r.json().await.map_err(|e| EmbeddingError::Http(e.to_string()))?;
                        if parsed.data.len() != batch.len() {
                            return Err(EmbeddingError::CountMismatch {
                                expected: batch.len(),
                                actual: parsed.data.len(),
                            });
                        }
                        let mut items = parsed.data;
                        items.sort_by_key(|item| item.index);
                        let mut vectors = Vec::with_capacity(items.len());
                        for item in items {
                            if item.embedding.len() != self.dimensions {
                                return Err(EmbeddingError::DimensionMismatch {
                                    expected: self.dimensions,
                                    actual: item.embedding.len(),
                                });
                            }
                            vectors.push(item.embedding);
                        }
                        return Ok(vectors);
                    }

                    let body = r.text().await.unwrap_or_default();
                    let retryable =
                        status == StatusCode::TOO_MANY_REQUESTS || status.is_server_error();
                    let err = EmbeddingError::ApiStatus {
                        status: status.as_u16(),
                        body: body.chars().take(400).collect(),
                    };
                    if retryable && attempt < self.max_retries {
                        let backoff_ms = 200u64 * (1u64 << attempt.min(5));
                        warn!(attempt, status = status.as_u16(), backoff_ms, "Retrying OpenRouter embeddings call");
                        tokio::time::sleep(Duration::from_millis(backoff_ms)).await;
                        last_err = Some(err);
                        continue;
                    }
                    return Err(err);
                }
                Err(e) => {
                    let err = EmbeddingError::Http(e.to_string());
                    if attempt < self.max_retries && (e.is_timeout() || e.is_connect()) {
                        let backoff_ms = 200u64 * (1u64 << attempt.min(5));
                        warn!(attempt, backoff_ms, "Retrying OpenRouter embeddings after transient network error");
                        tokio::time::sleep(Duration::from_millis(backoff_ms)).await;
                        last_err = Some(err);
                        continue;
                    }
                    return Err(err);
                }
            }
        }

        Err(last_err.unwrap_or_else(|| EmbeddingError::Http("exhausted retries".to_string())))
    }
}

#[async_trait]
impl EmbeddingProvider for OpenRouterEmbedder {
    fn model_name(&self) -> &str {
        &self.model
    }

    fn expected_dim(&self) -> usize {
        self.dimensions
    }

    async fn embed_batch(&self, texts: &[String]) -> Result<Vec<Vec<f32>>, EmbeddingError> {
        if texts.is_empty() {
            return Ok(Vec::new());
        }
        let mut all_vectors = Vec::with_capacity(texts.len());
        for chunk in texts.chunks(self.batch_size) {
            let batch_vecs = self.call_single_batch(chunk).await?;
            all_vectors.extend(batch_vecs);
        }
        Ok(all_vectors)
    }
}

#[derive(Serialize)]
struct OpenRouterChatRequest<'a> {
    model: &'a str,
    messages: &'a [ChatMessage],
    temperature: f32,
}

#[derive(Deserialize)]
struct OpenRouterChatResponse {
    choices: Vec<OpenRouterChatChoice>,
}

#[derive(Deserialize)]
struct OpenRouterChatChoice {
    message: OpenRouterChatChoiceMessage,
}

#[derive(Deserialize)]
struct OpenRouterChatChoiceMessage {
    content: Option<String>,
}

#[derive(Clone)]
pub struct OpenRouterChatClient {
    client: Client,
    base_url: String,
    api_key: String,
    model: String,
    max_retries: u32,
}

impl OpenRouterChatClient {
    pub fn new(
        base_url: String,
        api_key: String,
        model: String,
        timeout_secs: u64,
    ) -> Result<Self, ChatError> {
        if api_key.trim().is_empty() {
            return Err(ChatError::MissingApiKey);
        }
        let client = Client::builder()
            .timeout(Duration::from_secs(timeout_secs))
            .build()
            .map_err(|e| ChatError::Http(e.to_string()))?;

        Ok(Self {
            client,
            base_url: base_url.trim_end_matches('/').to_string(),
            api_key: api_key.trim().to_string(),
            model,
            max_retries: 2,
        })
    }

    pub fn with_max_retries(mut self, max_retries: u32) -> Self {
        self.max_retries = max_retries;
        self
    }
}

#[async_trait]
impl ChatProvider for OpenRouterChatClient {
    fn model_name(&self) -> &str {
        &self.model
    }

    async fn complete(&self, messages: &[ChatMessage]) -> Result<String, ChatError> {
        let url = format!("{}/chat/completions", self.base_url);
        let payload = OpenRouterChatRequest {
            model: &self.model,
            messages,
            temperature: 0.1,
        };

        let mut last_err: Option<ChatError> = None;

        for attempt in 0..=self.max_retries {
            let resp = self
                .client
                .post(&url)
                .bearer_auth(&self.api_key)
                .header("X-Title", "StockPilot AI")
                .json(&payload)
                .send()
                .await;

            match resp {
                Ok(r) => {
                    let status = r.status();
                    if status.is_success() {
                        let parsed: OpenRouterChatResponse =
                            r.json().await.map_err(|e| ChatError::Http(e.to_string()))?;
                        let content = parsed
                            .choices
                            .into_iter()
                            .next()
                            .and_then(|c| c.message.content)
                            .map(|s| s.trim().to_string())
                            .filter(|s| !s.is_empty())
                            .ok_or(ChatError::EmptyResponse)?;
                        return Ok(content);
                    }
                    let body = r.text().await.unwrap_or_default();
                    let retryable =
                        status == StatusCode::TOO_MANY_REQUESTS || status.is_server_error();
                    let err = ChatError::ApiStatus {
                        status: status.as_u16(),
                        body: body.chars().take(400).collect(),
                    };
                    if retryable && attempt < self.max_retries {
                        let backoff_ms = 200u64 * (1u64 << attempt.min(5));
                        warn!(attempt, status = status.as_u16(), backoff_ms, "Retrying OpenRouter chat call");
                        tokio::time::sleep(Duration::from_millis(backoff_ms)).await;
                        last_err = Some(err);
                        continue;
                    }
                    return Err(err);
                }
                Err(e) => {
                    let err = ChatError::Http(e.to_string());
                    if attempt < self.max_retries && (e.is_timeout() || e.is_connect()) {
                        let backoff_ms = 200u64 * (1u64 << attempt.min(5));
                        warn!(attempt, backoff_ms, "Retrying OpenRouter chat after transient network error");
                        tokio::time::sleep(Duration::from_millis(backoff_ms)).await;
                        last_err = Some(err);
                        continue;
                    }
                    return Err(err);
                }
            }
        }

        Err(last_err.unwrap_or_else(|| ChatError::Http("exhausted retries".to_string())))
    }
}
