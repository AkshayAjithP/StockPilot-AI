use serde::Serialize;
use sqlx::PgPool;
use thiserror::Error;

use crate::{
    openrouter::{ChatError, ChatProvider, EmbeddingError, EmbeddingProvider},
    rag::{
        prompt::{
            Citation, INSUFFICIENT_EVIDENCE_MESSAGE, build_citations, build_rag_messages,
            validate_inline_citations,
        },
        retriever::{RetrievalConfig, retrieve_global_chunks_hybrid},
    },
};

pub const MAX_QUESTION_LEN: usize = 2000;

#[derive(Debug, Clone, Serialize)]
pub struct AskResult {
    pub answer: String,
    pub grounded: bool,
    pub insufficient_evidence: bool,
    pub citations: Vec<Citation>,
    pub embedding_model: String,
    pub chat_model: String,
}

#[derive(Debug, Error)]
pub enum RagError {
    #[error("Question cannot be empty.")]
    EmptyQuestion,
    #[error("Question exceeds maximum length of {MAX_QUESTION_LEN} characters.")]
    QuestionTooLong,
    #[error("Embedding error: {0}")]
    Embedding(#[from] EmbeddingError),
    #[error("Retrieval database error: {0}")]
    Database(#[from] sqlx::Error),
    #[error("Generation error: {0}")]
    Chat(#[from] ChatError),
}

pub fn is_refusal_response(answer: &str) -> bool {
    let lower = answer.to_lowercase();
    const REFUSAL_PATTERNS: &[&str] = &[
        "does not provide enough information",
        "do not provide enough information",
        "does not contain enough information",
        "do not contain enough information",
        "does not contain any information",
        "do not contain any information",
        "does not provide any information",
        "do not provide any information",
        "does not provide sufficient information",
        "do not provide sufficient information",
        "does not contain sufficient information",
        "do not contain sufficient information",
        "insufficient information",
        "insufficient evidence",
        "not enough information in the",
        "not enough evidence in the",
        "cannot provide an answer based on the available",
        "cannot answer this question based on",
        "not covered in the provided",
        "not mentioned in the provided",
        "no information in the provided",
    ];
    REFUSAL_PATTERNS.iter().any(|p| lower.contains(p))
}

/// Orchestrates Phase 1 RAG question answering over `GLOBAL` knowledge documents.
/// Designed as a clean module boundary so future MCP tool orchestration can sit
/// alongside it without rewriting retrieval or citation logic.
pub async fn answer_question(
    pool: &PgPool,
    embedder: &dyn EmbeddingProvider,
    chat: &dyn ChatProvider,
    question: &str,
    top_k: usize,
    min_similarity: f32,
) -> Result<AskResult, RagError> {
    let cfg = RetrievalConfig {
        top_k,
        dense_min_similarity: min_similarity,
        ..RetrievalConfig::default()
    };
    answer_question_with_config(pool, embedder, chat, question, &cfg).await
}

pub async fn answer_question_with_config(
    pool: &PgPool,
    embedder: &dyn EmbeddingProvider,
    chat: &dyn ChatProvider,
    question: &str,
    cfg: &RetrievalConfig,
) -> Result<AskResult, RagError> {
    let trimmed = question.trim();
    if trimmed.is_empty() {
        return Err(RagError::EmptyQuestion);
    }
    if trimmed.chars().count() > MAX_QUESTION_LEN {
        return Err(RagError::QuestionTooLong);
    }

    // 1. Embed question with the EXACT same model and dimensions as stored document chunks
    let mut vecs = embedder.embed_batch(&[trimmed.to_string()]).await?;
    let query_vec = vecs.pop().ok_or_else(|| {
        RagError::Embedding(EmbeddingError::CountMismatch {
            expected: 1,
            actual: 0,
        })
    })?;
    if query_vec.len() != embedder.expected_dim() {
        return Err(RagError::Embedding(EmbeddingError::DimensionMismatch {
            expected: embedder.expected_dim(),
            actual: query_vec.len(),
        }));
    }

    // 2. Hybrid dense + lexical retrieval with strict GLOBAL scope & matching embedding model/dim
    let chunks = retrieve_global_chunks_hybrid(
        pool,
        query_vec,
        trimmed,
        embedder.model_name(),
        embedder.expected_dim(),
        cfg,
    )
    .await?;

    // 3. Return honest insufficient-evidence response without invoking the chat LLM
    if chunks.is_empty() {
        return Ok(AskResult {
            answer: INSUFFICIENT_EVIDENCE_MESSAGE.to_string(),
            grounded: false,
            insufficient_evidence: true,
            citations: Vec::new(),
            embedding_model: embedder.model_name().to_string(),
            chat_model: chat.model_name().to_string(),
        });
    }

    // 4. Generate grounded answer strictly from retrieved chunks
    let messages = build_rag_messages(trimmed, &chunks);
    let raw_answer = chat.complete(&messages).await?;
    let validated = validate_inline_citations(&raw_answer, &chunks);
    let answer = validated.answer;
    let citations = build_citations(&chunks);

    let insufficient = is_refusal_response(&answer);

    Ok(AskResult {
        answer,
        grounded: !insufficient,
        insufficient_evidence: insufficient,
        citations,
        embedding_model: embedder.model_name().to_string(),
        chat_model: chat.model_name().to_string(),
    })
}
