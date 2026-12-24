use std::{path::Path, sync::atomic::{AtomicUsize, Ordering}};

use async_trait::async_trait;
use serde_json::json;
use stockpilot_ai_service::{
    db::connect_pool,
    ingest::{
        chunker::{OVERLAP_TOKENS, TARGET_MAX_TOKENS, chunk_pages},
        pdf::{ExtractedPage, extract_pdf_from_bytes, extract_pdf_from_file},
        pipeline::{IngestError, IngestRequest, ingest_pdf_bytes},
    },
    openrouter::{EmbeddingError, EmbeddingProvider, OpenRouterEmbedder},
};
use wiremock::{
    Mock, MockServer, ResponseTemplate,
    matchers::{header, method, path},
};

struct MockEmbedder {
    dim: usize,
    fail: bool,
    calls: AtomicUsize,
}

#[async_trait]
impl EmbeddingProvider for MockEmbedder {
    fn model_name(&self) -> &str {
        "openai/text-embedding-3-small"
    }
    fn expected_dim(&self) -> usize {
        self.dim
    }
    async fn embed_batch(&self, texts: &[String]) -> Result<Vec<Vec<f32>>, EmbeddingError> {
        self.calls.fetch_add(1, Ordering::SeqCst);
        if self.fail {
            return Err(EmbeddingError::ApiStatus {
                status: 503,
                body: "mock upstream failure".to_string(),
            });
        }
        Ok(texts
            .iter()
            .enumerate()
            .map(|(i, t)| {
                let mut v = vec![0.0f32; self.dim];
                v[i % self.dim] = 1.0;
                v[(i + t.len()) % self.dim] = 0.5;
                v
            })
            .collect())
    }
}

#[test]
fn extract_real_sp_kb_01_pdf_and_preserve_pages() {
    let pdf_path = Path::new("../docs/knowledge-base/01-stockpilot-system-overview.pdf");
    let extracted = extract_pdf_from_file(pdf_path).expect("should extract SP-KB-01 PDF");

    assert!(extracted.page_count >= 10, "expected multi-page PDF, got {}", extracted.page_count);
    assert_eq!(extracted.pages.len(), extracted.page_count);
    assert_eq!(extracted.pages.first().unwrap().page_number, 1);
    assert_eq!(
        extracted.pages.last().unwrap().page_number,
        extracted.page_count
    );

    let full_text: String = extracted
        .pages
        .iter()
        .map(|p| p.text.as_str())
        .collect::<Vec<_>>()
        .join("\n");
    assert!(full_text.contains("StockPilot"), "missing product name");
    assert!(full_text.contains("SP-KB-01"), "missing document ID");

    let chunks = chunk_pages(
        &extracted.pages,
        "SP-KB-01",
        "1.0",
        TARGET_MAX_TOKENS,
        OVERLAP_TOKENS,
    );
    assert!(!chunks.is_empty(), "chunker should produce chunks");
    for (idx, c) in chunks.iter().enumerate() {
        assert_eq!(c.chunk_index, idx);
        assert_eq!(c.document_code, "SP-KB-01");
        assert_eq!(c.version, "1.0");
        assert!(c.page_start >= 1 && c.page_end >= c.page_start);
        assert!(c.page_end <= extracted.page_count);
        assert_eq!(c.content_sha256.len(), 64);
        assert!(!c.section_heading.is_empty());
    }

    let min_t = chunks.iter().map(|c| c.token_estimate).min().unwrap();
    let max_t = chunks.iter().map(|c| c.token_estimate).max().unwrap();
    let avg_t = chunks.iter().map(|c| c.token_estimate).sum::<usize>() / chunks.len();
    println!(
        "SP-KB-01 STATS: pages={} chunks={} tokens(min={}, avg={}, max={}) sha256={}",
        extracted.page_count,
        chunks.len(),
        min_t,
        avg_t,
        max_t,
        &extracted.content_sha256[..16]
    );
}

#[test]
fn invalid_pdf_header_is_rejected() {
    let err = extract_pdf_from_bytes(b"not a pdf").expect_err("must reject invalid PDF");
    assert!(err.to_string().contains("missing %PDF- header"));
}

#[test]
fn chunker_never_merges_unrelated_sections_and_preserves_tables() {
    let pages = vec![
        ExtractedPage {
            page_number: 1,
            text: [
                "1. Document information",
                "Title | StockPilot System Overview",
                "Document ID | SP-KB-01",
                "Version | 1.0",
                "",
                "2. Security rules",
                "Every request requires an active session cookie.",
                "CSRF tokens are checked on state-changing routes.",
            ]
            .join("\n"),
        },
        ExtractedPage {
            page_number: 2,
            text: "3. Inventory valuation\nMoving Weighted Average Cost updates on receipt.".to_string(),
        },
    ];

    let chunks = chunk_pages(&pages, "SP-KB-01", "1.0", 800, 100);
    assert_eq!(chunks.len(), 3, "expected 3 separate sections, got {}", chunks.len());
    assert_eq!(chunks[0].section_heading, "1. Document information");
    assert!(chunks[0].content.contains("Document ID | SP-KB-01"));
    assert_eq!(chunks[0].page_start, 1);
    assert_eq!(chunks[1].section_heading, "2. Security rules");
    assert!(chunks[1].content.contains("CSRF tokens"));
    assert_eq!(chunks[2].section_heading, "3. Inventory valuation");
    assert_eq!(chunks[2].page_start, 2);
}

#[tokio::test]
async fn openrouter_embedder_batches_sorts_by_index_and_retries_429() {
    let server = MockServer::start().await;

    Mock::given(method("POST"))
        .and(path("/embeddings"))
        .and(header("authorization", "Bearer test-key-123"))
        .respond_with(ResponseTemplate::new(429).set_body_string("rate limited"))
        .up_to_n_times(1)
        .mount(&server)
        .await;

    Mock::given(method("POST"))
        .and(path("/embeddings"))
        .and(header("authorization", "Bearer test-key-123"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "data": [
                { "index": 1, "embedding": [0.2, 0.3, 0.4] },
                { "index": 0, "embedding": [0.1, 0.2, 0.3] }
            ]
        })))
        .mount(&server)
        .await;

    let embedder = OpenRouterEmbedder::new(
        server.uri(),
        "test-key-123".to_string(),
        "openai/text-embedding-3-small".to_string(),
        3,
        10,
    )
    .unwrap()
    .with_max_retries(2);

    let vecs = embedder
        .embed_batch(&["first".to_string(), "second".to_string()])
        .await
        .expect("should succeed after single 429 retry");

    assert_eq!(vecs.len(), 2);
    assert_eq!(vecs[0], vec![0.1, 0.2, 0.3]);
    assert_eq!(vecs[1], vec![0.2, 0.3, 0.4]);
}

#[tokio::test]
async fn openrouter_embedder_rejects_dimension_mismatch() {
    let server = MockServer::start().await;
    Mock::given(method("POST"))
        .and(path("/embeddings"))
        .respond_with(ResponseTemplate::new(200).set_body_json(json!({
            "data": [{ "index": 0, "embedding": [0.1, 0.2] }]
        })))
        .mount(&server)
        .await;

    let embedder = OpenRouterEmbedder::new(
        server.uri(),
        "test-key".to_string(),
        "openai/text-embedding-3-small".to_string(),
        1536,
        10,
    )
    .unwrap();

    let err = embedder
        .embed_batch(&["hello".to_string()])
        .await
        .expect_err("must reject wrong dimension");
    assert!(matches!(err, EmbeddingError::DimensionMismatch { expected: 1536, actual: 2 }));
}

#[tokio::test]
async fn local_pgvector_idempotent_ingestion_version_update_and_rollback() {
    let db_url = std::env::var("TEST_DATABASE_URL").unwrap_or_else(|_| {
        "postgresql://stockpilot_dev:stockpilot_local_dev_only@127.0.0.1:5433/stockpilot_dev"
            .to_string()
    });
    let pool = match connect_pool(&db_url).await {
        Ok(p) => p,
        Err(e) => {
            eprintln!("Skipping local PG integration test (DB unavailable): {e}");
            return;
        }
    };

    let test_doc_code = "SP-KB-TEST-PHC";
    let pdf_bytes = std::fs::read("../docs/knowledge-base/01-stockpilot-system-overview.pdf")
        .expect("read SP-KB-01 PDF");

    // Ensure clean slate for isolated test doc code
    let _ = sqlx::query("DELETE FROM ai_knowledge_documents WHERE document_code = $1")
        .bind(test_doc_code)
        .execute(&pool)
        .await;

    let req_v1 = IngestRequest {
        document_code: test_doc_code.to_string(),
        title: "Test StockPilot Overview".to_string(),
        version: "1.0".to_string(),
        scope: "GLOBAL".to_string(),
        source_filename: "01-stockpilot-system-overview.pdf".to_string(),
        force: false,
    };

    // 1. Non-GLOBAL scope rejected
    let tenant_req = IngestRequest {
        scope: "TENANT".to_string(),
        ..req_v1.clone()
    };
    let ok_embedder = MockEmbedder {
        dim: 1536,
        fail: false,
        calls: AtomicUsize::new(0),
    };
    assert!(matches!(
        ingest_pdf_bytes(&pool, &ok_embedder, &tenant_req, &pdf_bytes).await,
        Err(IngestError::UnsupportedScope(_))
    ));

    // 2. Initial ingestion succeeds
    let r1 = ingest_pdf_bytes(&pool, &ok_embedder, &req_v1, &pdf_bytes)
        .await
        .expect("initial mock ingestion should succeed");
    assert!(!r1.skipped_unchanged);
    assert!(r1.chunk_count > 0);
    assert_eq!(r1.embeddings_stored, r1.chunk_count);
    let calls_after_first = ok_embedder.calls.load(Ordering::SeqCst);
    assert_eq!(calls_after_first, 1);

    // 3. Re-ingesting unchanged document skips (0 duplicate chunks, 0 extra embedding calls)
    let r2 = ingest_pdf_bytes(&pool, &ok_embedder, &req_v1, &pdf_bytes)
        .await
        .expect("idempotent re-ingest should skip");
    assert!(r2.skipped_unchanged);
    assert_eq!(r2.embeddings_stored, 0);
    assert_eq!(r2.chunk_count, r1.chunk_count);
    assert_eq!(ok_embedder.calls.load(Ordering::SeqCst), calls_after_first);

    // 4. Failed embedding on version bump leaves v1.0 intact (rollback safety)
    let failing_embedder = MockEmbedder {
        dim: 1536,
        fail: true,
        calls: AtomicUsize::new(0),
    };
    let req_v2 = IngestRequest {
        version: "2.0".to_string(),
        ..req_v1.clone()
    };
    assert!(ingest_pdf_bytes(&pool, &failing_embedder, &req_v2, &pdf_bytes).await.is_err());
    let current_ver: String =
        sqlx::query_scalar("SELECT version FROM ai_knowledge_documents WHERE document_code = $1")
            .bind(test_doc_code)
            .fetch_one(&pool)
            .await
            .unwrap();
    assert_eq!(current_ver, "1.0");

    // 5. Successful version bump replaces chunks cleanly with zero stale rows
    let r3 = ingest_pdf_bytes(&pool, &ok_embedder, &req_v2, &pdf_bytes)
        .await
        .expect("version bump should succeed");
    assert!(!r3.skipped_unchanged);
    assert_eq!(r3.version, "2.0");
    let stored_chunks: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM ai_knowledge_chunks c \
         JOIN ai_knowledge_documents d ON d.id = c.document_id \
         WHERE d.document_code = $1",
    )
    .bind(test_doc_code)
    .fetch_one(&pool)
    .await
    .unwrap();
    assert_eq!(stored_chunks, r3.chunk_count as i64);

    // Clean up isolated test document
    sqlx::query("DELETE FROM ai_knowledge_documents WHERE document_code = $1")
        .bind(test_doc_code)
        .execute(&pool)
        .await
        .unwrap();
}
