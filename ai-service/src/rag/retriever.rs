use std::collections::HashSet;

use pgvector::Vector;
use serde::Serialize;
use sqlx::PgPool;

/// Retrieved knowledge chunk formatted for grounding and citation generation.
/// Intentionally omits internal database UUIDs and raw embedding vectors.
#[derive(Debug, Clone, Serialize)]
pub struct RetrievedChunk {
    pub document_code: String,
    pub document_title: String,
    pub version: String,
    pub section_heading: Option<String>,
    pub page_start: i32,
    pub page_end: i32,
    pub content: String,
    pub content_sha256: String,
    pub similarity: f64,
    #[serde(default)]
    pub lexical_score: f64,
    #[serde(default)]
    pub rrf_score: f64,
    #[serde(default)]
    pub document_page_count: Option<i32>,
}

/// Configurable parameters for hybrid dense + lexical retrieval with RRF fusion.
#[derive(Debug, Clone)]
pub struct RetrievalConfig {
    pub top_k: usize,
    pub candidate_k: usize,
    pub dense_min_similarity: f32,
    pub lexical_sim_floor: f32,
    pub lexical_min_rank: f32,
    pub rrf_k: f32,
    pub max_context_chars: usize,
}

impl Default for RetrievalConfig {
    fn default() -> Self {
        Self {
            top_k: 6,
            candidate_k: 24,
            dense_min_similarity: 0.35,
            lexical_sim_floor: 0.20,
            lexical_min_rank: 0.08,
            rrf_k: 60.0,
            max_context_chars: 12000,
        }
    }
}

/// Normalize natural-language question into safe lexical terms for an OR-style
/// PostgreSQL `tsquery` so exact technical identifiers, numbers, and error codes
/// (e.g. `503`, `429`, `track_batches`, `HTTP`, `PNG`) boost matching chunks without
/// requiring every conversational word to appear in the same excerpt.
pub fn extract_lexical_terms(question: &str) -> Vec<String> {
    const STOP_WORDS: &[&str] = &[
        "the", "and", "for", "with", "that", "this", "from", "what", "how", "why",
        "when", "where", "who", "are", "was", "were", "will", "would", "could",
        "should", "can", "does", "did", "not", "has", "have", "had", "been",
        "into", "about", "their", "there", "them", "then", "than", "they", "you",
        "your", "our", "its", "any", "all", "also", "such", "each", "only", "more",
        "most", "some", "which", "while", "using", "used", "use", "stockpilot",
        "valid", "returns", "return", "saved", "rejected", "exist", "does",
    ];

    let mut terms = Vec::new();
    let mut seen = HashSet::new();

    for raw in question.split(|c: char| !(c.is_ascii_alphanumeric() || c == '_' || c == '-')) {
        let trimmed = raw.trim_matches(|c: char| c == '-' || c == '_');
        if trimmed.is_empty() {
            continue;
        }
        let lower = trimmed.to_ascii_lowercase();
        let is_short_num = lower.len() >= 3 && lower.chars().all(|c| c.is_ascii_digit());
        if lower.len() < 3 && !is_short_num {
            continue;
        }
        if STOP_WORDS.contains(&lower.as_str()) {
            continue;
        }
        if seen.insert(lower.clone()) {
            terms.push(lower);
        }
        if terms.len() >= 24 {
            break;
        }
    }

    terms
}

/// Format extracted terms into a safe single-quoted PostgreSQL OR tsquery expression.
/// Each token contains only `[a-z0-9_-]`, preventing tsquery syntax errors or injection.
fn build_or_tsquery(question: &str) -> Option<String> {
    let terms = extract_lexical_terms(question);
    if terms.is_empty() {
        return None;
    }
    let expr = terms
        .into_iter()
        .map(|t| format!("'{t}'"))
        .collect::<Vec<_>>()
        .join(" | ");
    Some(expr)
}

/// Hybrid retrieval combining:
/// 1. Dense pgvector cosine similarity over `c.embedding`.
/// 2. Lexical PostgreSQL full-text search over `c.search_tsv` (GIN-indexed).
/// 3. Reciprocal Rank Fusion (RRF) so neither signal completely suppresses the other.
/// 4. Strict `GLOBAL` scope + exact `embedding_model` / `embedding_dim` filters on BOTH legs.
/// 5. Exact + near-duplicate overlap deduplication and total context character cap.
pub async fn retrieve_global_chunks_hybrid(
    pool: &PgPool,
    query_embedding: Vec<f32>,
    question: &str,
    embedding_model: &str,
    embedding_dim: usize,
    cfg: &RetrievalConfig,
) -> Result<Vec<RetrievedChunk>, sqlx::Error> {
    let top_k = cfg.top_k.max(1);
    let candidate_k = cfg.candidate_k.max(top_k * 2).min(100) as i64;
    let query_vec = Vector::from(query_embedding);
    let or_tsquery = build_or_tsquery(question);
    let fetch_limit = (top_k * 2).min(40) as i64;
    let rrf_k = cfg.rrf_k.max(1.0) as f64;
    let lex_min_rank = cfg.lexical_min_rank.clamp(0.0, 1.0) as f64;
    let dense_min_sim = cfg.dense_min_similarity.clamp(0.0, 1.0) as f64;
    let lex_sim_floor = cfg.lexical_sim_floor.clamp(0.0, 1.0) as f64;

    let rows: Vec<(
        String,
        String,
        String,
        Option<String>,
        i32,
        i32,
        String,
        String,
        f64,
        f64,
        f64,
        i32,
    )> = sqlx::query_as(
        "WITH tsq AS ( \
            SELECT \
                CASE WHEN $5::text IS NOT NULL THEN to_tsquery('english', $5) ELSE NULL::tsquery END AS query_or, \
                websearch_to_tsquery('english', $6) AS query_ws \
         ), \
         dense AS ( \
            SELECT c.id, \
                   (1.0 - (c.embedding <=> $1))::float8 AS similarity, \
                   ROW_NUMBER() OVER (ORDER BY c.embedding <=> $1 ASC) AS dense_rank \
            FROM ai_knowledge_chunks c \
            JOIN ai_knowledge_documents d ON d.id = c.document_id \
            WHERE d.is_active = TRUE \
              AND d.scope = 'GLOBAL' \
              AND d.embedding_model = $2 \
              AND d.embedding_dim = $3 \
            ORDER BY c.embedding <=> $1 ASC \
            LIMIT $4 \
         ), \
         lexical AS ( \
            SELECT c.id, \
                   GREATEST( \
                       COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_or FROM tsq), 32), 0.0), \
                       COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_ws FROM tsq), 32), 0.0) * 1.5 \
                   )::float8 AS lex_score, \
                   ROW_NUMBER() OVER ( \
                       ORDER BY GREATEST( \
                           COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_or FROM tsq), 32), 0.0), \
                           COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_ws FROM tsq), 32), 0.0) * 1.5 \
                       ) DESC \
                   ) AS lex_rank \
            FROM ai_knowledge_chunks c \
            JOIN ai_knowledge_documents d ON d.id = c.document_id \
            WHERE d.is_active = TRUE \
              AND d.scope = 'GLOBAL' \
              AND d.embedding_model = $2 \
              AND d.embedding_dim = $3 \
              AND ( \
                  ((SELECT query_or FROM tsq) IS NOT NULL AND c.search_tsv @@ (SELECT query_or FROM tsq)) \
                  OR c.search_tsv @@ (SELECT query_ws FROM tsq) \
              ) \
            ORDER BY lex_score DESC \
            LIMIT $4 \
         ), \
         fused AS ( \
            SELECT \
                COALESCE(dn.id, lx.id) AS id, \
                COALESCE(dn.similarity, (1.0 - (c.embedding <=> $1))::float8) AS similarity, \
                COALESCE(lx.lex_score, 0.0) AS lexical_score, \
                ( \
                    CASE WHEN dn.dense_rank IS NOT NULL THEN 1.0 / ($7 + dn.dense_rank) ELSE 0.0 END + \
                    CASE WHEN lx.lex_rank IS NOT NULL AND lx.lex_score >= $8 THEN 1.0 / ($7 + lx.lex_rank) ELSE 0.0 END \
                )::float8 AS rrf_score \
            FROM dense dn \
            FULL OUTER JOIN lexical lx ON lx.id = dn.id \
            JOIN ai_knowledge_chunks c ON c.id = COALESCE(dn.id, lx.id) \
         ) \
         SELECT d.document_code, d.title, d.version, c.section_heading, \
                c.page_start, c.page_end, c.content, c.content_sha256, \
                f.similarity, f.lexical_score, f.rrf_score, d.page_count \
         FROM fused f \
         JOIN ai_knowledge_chunks c ON c.id = f.id \
         JOIN ai_knowledge_documents d ON d.id = c.document_id \
         WHERE (f.similarity >= $9) \
            OR (f.lexical_score >= $8 AND f.similarity >= $10) \
         ORDER BY f.rrf_score DESC, f.similarity DESC \
         LIMIT $11",
    )
    .bind(query_vec)
    .bind(embedding_model)
    .bind(embedding_dim as i32)
    .bind(candidate_k)
    .bind(or_tsquery)
    .bind(question)
    .bind(rrf_k)
    .bind(lex_min_rank)
    .bind(dense_min_sim)
    .bind(lex_sim_floor)
    .bind(fetch_limit)
    .fetch_all(pool)
    .await?;

    let mut seen_hashes = HashSet::new();
    let mut deduped: Vec<RetrievedChunk> = Vec::new();

    for (
        document_code,
        document_title,
        version,
        section_heading,
        page_start,
        page_end,
        content,
        content_sha256,
        similarity,
        lexical_score,
        rrf_score,
        document_page_count,
    ) in rows
    {
        if !seen_hashes.insert(content_sha256.clone()) {
            continue;
        }
        // Skip near-duplicate overlapping chunks from the same document/section
        if is_near_duplicate(&deduped, &document_code, section_heading.as_deref(), &content) {
            continue;
        }
        deduped.push(RetrievedChunk {
            document_code,
            document_title,
            version,
            section_heading,
            page_start,
            page_end,
            content,
            content_sha256,
            similarity,
            lexical_score,
            rrf_score,
            document_page_count: Some(document_page_count),
        });
    }

    // Two-pass selection with gentle document diversity:
    // Pass 1 caps a single document at 3 slots (when top_k >= 4) so one large
    // document cannot crowd out a strong relevant hit from another document.
    // Pass 2 backfills remaining slots in pure RRF order so single-doc queries
    // are never harmed and unrelated documents are never forced in.
    Ok(select_with_doc_diversity(
        deduped,
        top_k,
        cfg.max_context_chars,
        if top_k >= 4 { 3 } else { top_k },
    ))
}

/// Select up to `top_k` chunks respecting `max_context_chars` and preferring
/// at most `max_per_doc` chunks per document before backfilling in RRF order.
pub fn select_with_doc_diversity(
    candidates: Vec<RetrievedChunk>,
    top_k: usize,
    max_context_chars: usize,
    max_per_doc: usize,
) -> Vec<RetrievedChunk> {
    use std::collections::HashMap;

    let mut selected: Vec<RetrievedChunk> = Vec::new();
    let mut deferred: Vec<RetrievedChunk> = Vec::new();
    let mut per_doc: HashMap<String, usize> = HashMap::new();
    let mut total_chars = 0usize;

    for chunk in candidates {
        if selected.len() >= top_k {
            break;
        }
        let doc_count = per_doc.get(&chunk.document_code).copied().unwrap_or(0);
        if doc_count >= max_per_doc {
            deferred.push(chunk);
            continue;
        }
        let chunk_chars = chunk.content.chars().count();
        if !selected.is_empty() && total_chars + chunk_chars > max_context_chars {
            continue;
        }
        total_chars += chunk_chars;
        *per_doc.entry(chunk.document_code.clone()).or_insert(0) += 1;
        selected.push(chunk);
    }

    // Backfill remaining slots in original RRF order when no other doc had candidates
    for chunk in deferred {
        if selected.len() >= top_k {
            break;
        }
        let chunk_chars = chunk.content.chars().count();
        if !selected.is_empty() && total_chars + chunk_chars > max_context_chars {
            continue;
        }
        total_chars += chunk_chars;
        selected.push(chunk);
    }

    selected
}

/// Detect whether `content` overlaps heavily (>80% line containment) with an
/// already-selected chunk from the same document and section heading.
fn is_near_duplicate(
    selected: &[RetrievedChunk],
    document_code: &str,
    section_heading: Option<&str>,
    content: &str,
) -> bool {
    let candidate_lines: HashSet<&str> = content
        .lines()
        .map(|l| l.trim())
        .filter(|l| l.len() >= 18)
        .collect();
    if candidate_lines.len() < 3 {
        return false;
    }

    for existing in selected {
        if existing.document_code != document_code {
            continue;
        }
        if existing.section_heading.as_deref() != section_heading {
            continue;
        }
        let existing_lines: HashSet<&str> = existing
            .content
            .lines()
            .map(|l| l.trim())
            .filter(|l| l.len() >= 18)
            .collect();
        let overlap = candidate_lines.intersection(&existing_lines).count();
        let ratio = overlap as f64 / candidate_lines.len() as f64;
        if ratio >= 0.80 {
            return true;
        }
    }
    false
}

/// Backward-compatible dense-only helper preserved for existing tests/callers.
pub async fn retrieve_global_chunks(
    pool: &PgPool,
    query_embedding: Vec<f32>,
    embedding_model: &str,
    embedding_dim: usize,
    top_k: usize,
    min_similarity: f32,
) -> Result<Vec<RetrievedChunk>, sqlx::Error> {
    let fetch_limit = (top_k.max(1) * 2).min(40) as i64;
    let query_vec = Vector::from(query_embedding);

    let rows: Vec<(
        String,
        String,
        String,
        Option<String>,
        i32,
        i32,
        String,
        String,
        f64,
        i32,
    )> = sqlx::query_as(
        "SELECT d.document_code, d.title, d.version, c.section_heading, \
                c.page_start, c.page_end, c.content, c.content_sha256, \
                (1.0 - (c.embedding <=> $1))::float8 AS similarity, d.page_count \
         FROM ai_knowledge_chunks c \
         JOIN ai_knowledge_documents d ON d.id = c.document_id \
         WHERE d.is_active = TRUE \
           AND d.scope = 'GLOBAL' \
           AND d.embedding_model = $2 \
           AND d.embedding_dim = $3 \
         ORDER BY c.embedding <=> $1 ASC \
         LIMIT $4",
    )
    .bind(query_vec)
    .bind(embedding_model)
    .bind(embedding_dim as i32)
    .bind(fetch_limit)
    .fetch_all(pool)
    .await?;

    let threshold = min_similarity as f64;
    let mut seen_hashes = HashSet::new();
    let mut results = Vec::new();

    for (
        document_code,
        document_title,
        version,
        section_heading,
        page_start,
        page_end,
        content,
        content_sha256,
        similarity,
        document_page_count,
    ) in rows
    {
        if similarity < threshold {
            continue;
        }
        if !seen_hashes.insert(content_sha256.clone()) {
            continue;
        }
        results.push(RetrievedChunk {
            document_code,
            document_title,
            version,
            section_heading,
            page_start,
            page_end,
            content,
            content_sha256,
            similarity,
            lexical_score: 0.0,
            rrf_score: similarity,
            document_page_count: Some(document_page_count),
        });
        if results.len() >= top_k.max(1) {
            break;
        }
    }

    Ok(results)
}
