use std::time::Instant;

use pgvector::Vector;
use serde::Serialize;
use sqlx::PgPool;
use thiserror::Error;
use uuid::Uuid;

use crate::{
    config::SUPPORTED_INITIAL_SCOPE,
    ingest::{
        chunker::{OVERLAP_TOKENS, TARGET_MAX_TOKENS, chunk_pages},
        pdf::{PdfError, extract_pdf_from_bytes},
    },
    openrouter::{EmbeddingError, EmbeddingProvider},
};

#[derive(Debug, Clone)]
pub struct IngestRequest {
    pub document_code: String,
    pub title: String,
    pub version: String,
    pub scope: String,
    pub source_filename: String,
    pub force: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct IngestReport {
    pub document_code: String,
    pub title: String,
    pub version: String,
    pub scope: String,
    pub page_count: usize,
    pub chunk_count: usize,
    pub embedding_model: String,
    pub embedding_dim: usize,
    pub embeddings_stored: usize,
    pub skipped_unchanged: bool,
    pub content_sha256: String,
    pub duration_ms: u128,
}

#[derive(Debug, Error)]
pub enum IngestError {
    #[error("Unsupported scope '{0}'. Phase 1 ingestion only allows GLOBAL documents.")]
    UnsupportedScope(String),
    #[error("PDF error: {0}")]
    Pdf(#[from] PdfError),
    #[error("No chunks generated from document")]
    EmptyChunks,
    #[error("Embedding error: {0}")]
    Embedding(#[from] EmbeddingError),
    #[error("Database error: {0}")]
    Database(#[from] sqlx::Error),
}

pub async fn ingest_pdf_bytes(
    pool: &PgPool,
    embedder: &dyn EmbeddingProvider,
    req: &IngestRequest,
    pdf_bytes: &[u8],
) -> Result<IngestReport, IngestError> {
    let started = Instant::now();
    let scope = req.scope.trim().to_uppercase();
    if scope != SUPPORTED_INITIAL_SCOPE {
        return Err(IngestError::UnsupportedScope(scope));
    }

    let extracted = extract_pdf_from_bytes(pdf_bytes)?;

    // Idempotency check: skip unchanged document unless force=true
    if !req.force {
        let existing: Option<(String, String, String, i32, i64)> = sqlx::query_as(
            "SELECT d.content_sha256, d.version, d.embedding_model, d.embedding_dim, \
                    (SELECT count(*) FROM ai_knowledge_chunks c WHERE c.document_id = d.id) \
             FROM ai_knowledge_documents d \
             WHERE d.document_code = $1 AND d.is_active = TRUE",
        )
        .bind(&req.document_code)
        .fetch_optional(pool)
        .await?;

        if let Some((sha, ver, model, dim, chunk_cnt)) = existing
            && sha == extracted.content_sha256
            && ver == req.version
            && model == embedder.model_name()
            && dim == embedder.expected_dim() as i32
            && chunk_cnt > 0
        {
            return Ok(IngestReport {
                document_code: req.document_code.clone(),
                title: req.title.clone(),
                version: req.version.clone(),
                scope,
                page_count: extracted.page_count,
                chunk_count: chunk_cnt as usize,
                embedding_model: model,
                embedding_dim: dim as usize,
                embeddings_stored: 0,
                skipped_unchanged: true,
                content_sha256: extracted.content_sha256,
                duration_ms: started.elapsed().as_millis(),
            });
        }
    }

    let chunks = chunk_pages(
        &extracted.pages,
        &req.document_code,
        &req.version,
        TARGET_MAX_TOKENS,
        OVERLAP_TOKENS,
    );
    if chunks.is_empty() {
        return Err(IngestError::EmptyChunks);
    }

    // Generate embeddings BEFORE opening a write transaction so API failures never mutate DB.
    let inputs: Vec<String> = chunks
        .iter()
        .map(|c| {
            format!(
                "Document: {} ({}, v{})\nSection: {}\n\n{}",
                req.title, c.document_code, c.version, c.section_heading, c.content
            )
        })
        .collect();

    let embeddings = embedder.embed_batch(&inputs).await?;
    if embeddings.len() != chunks.len() {
        return Err(IngestError::Embedding(EmbeddingError::CountMismatch {
            expected: chunks.len(),
            actual: embeddings.len(),
        }));
    }
    for vec in &embeddings {
        if vec.len() != embedder.expected_dim() {
            return Err(IngestError::Embedding(EmbeddingError::DimensionMismatch {
                expected: embedder.expected_dim(),
                actual: vec.len(),
            }));
        }
    }

    // Atomic upsert: replace stale chunks only after all embeddings succeed
    let mut tx = pool.begin().await?;
    let new_doc_id = Uuid::new_v4();

    let doc_id: Uuid = sqlx::query_scalar(
        "INSERT INTO ai_knowledge_documents ( \
            id, document_code, title, version, scope, company_id, owner_user_id, \
            source_filename, content_sha256, page_count, is_active, \
            embedding_model, embedding_dim, ingested_at, updated_at \
         ) VALUES ( \
            $1, $2, $3, $4, 'GLOBAL', NULL, NULL, \
            $5, $6, $7, TRUE, \
            $8, $9, now(), now() \
         ) \
         ON CONFLICT (document_code) DO UPDATE SET \
            title = EXCLUDED.title, \
            version = EXCLUDED.version, \
            scope = 'GLOBAL', \
            company_id = NULL, \
            owner_user_id = NULL, \
            source_filename = EXCLUDED.source_filename, \
            content_sha256 = EXCLUDED.content_sha256, \
            page_count = EXCLUDED.page_count, \
            is_active = TRUE, \
            embedding_model = EXCLUDED.embedding_model, \
            embedding_dim = EXCLUDED.embedding_dim, \
            updated_at = now() \
         RETURNING id",
    )
    .bind(new_doc_id)
    .bind(&req.document_code)
    .bind(&req.title)
    .bind(&req.version)
    .bind(&req.source_filename)
    .bind(&extracted.content_sha256)
    .bind(extracted.page_count as i32)
    .bind(embedder.model_name())
    .bind(embedder.expected_dim() as i32)
    .fetch_one(&mut *tx)
    .await?;

    // Clear previous chunks for safe version updates (zero stale chunks)
    sqlx::query("DELETE FROM ai_knowledge_chunks WHERE document_id = $1")
        .bind(doc_id)
        .execute(&mut *tx)
        .await?;

    for (chunk, emb) in chunks.iter().zip(embeddings.into_iter()) {
        sqlx::query(
            "INSERT INTO ai_knowledge_chunks ( \
                id, document_id, chunk_index, section_heading, \
                page_start, page_end, content, content_sha256, \
                token_estimate, embedding \
             ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
        )
        .bind(Uuid::new_v4())
        .bind(doc_id)
        .bind(chunk.chunk_index as i32)
        .bind(&chunk.section_heading)
        .bind(chunk.page_start as i32)
        .bind(chunk.page_end as i32)
        .bind(&chunk.content)
        .bind(&chunk.content_sha256)
        .bind(chunk.token_estimate as i32)
        .bind(Vector::from(emb))
        .execute(&mut *tx)
        .await?;
    }

    tx.commit().await?;

    Ok(IngestReport {
        document_code: req.document_code.clone(),
        title: req.title.clone(),
        version: req.version.clone(),
        scope,
        page_count: extracted.page_count,
        chunk_count: chunks.len(),
        embedding_model: embedder.model_name().to_string(),
        embedding_dim: embedder.expected_dim(),
        embeddings_stored: chunks.len(),
        skipped_unchanged: false,
        content_sha256: extracted.content_sha256,
        duration_ms: started.elapsed().as_millis(),
    })
}
