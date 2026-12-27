"""Hybrid retrieval, mirroring `ai-service/src/rag/retriever.rs`.

Change nothing here on its own: both engines must rank the same chunks the same way.
"""

import re
from dataclasses import dataclass

from sqlalchemy import Engine, text

from app.rag.config import RetrievalConfig
from app.rag.database import fetch_all
from app.rag.deadline import Deadline
from app.rag.text import to_f32, trim

STOP_WORDS = frozenset(
    """
    the and for with that this from what how why when where who are was were will would
    could should can does did not has have had been into about their there them then than
    they you your our its any all also such each only more most some which while using
    used use stockpilot valid returns return saved rejected exist
    """.split()
)
_MAX_TERMS = 24
_MIN_LINE_BYTES = 18
_MIN_LINES = 3
_DUPLICATE_RATIO = 0.80

HYBRID_SQL = """
WITH tsq AS (
    SELECT
        CASE WHEN CAST(:or_tsquery AS text) IS NOT NULL THEN to_tsquery('english', CAST(:or_tsquery AS text)) ELSE NULL::tsquery END AS query_or,
        websearch_to_tsquery('english', CAST(:question AS text)) AS query_ws
),
dense AS (
    SELECT c.id,
           (1.0 - (c.embedding <=> CAST(:query_vec AS vector)))::float8 AS similarity,
           ROW_NUMBER() OVER (ORDER BY c.embedding <=> CAST(:query_vec AS vector) ASC) AS dense_rank
    FROM ai_knowledge_chunks c
    JOIN ai_knowledge_documents d ON d.id = c.document_id
    WHERE d.is_active = TRUE
      AND d.scope = 'GLOBAL'
      AND d.embedding_model = :embedding_model
      AND d.embedding_dim = :embedding_dim
    ORDER BY c.embedding <=> CAST(:query_vec AS vector) ASC
    LIMIT :candidate_k
),
lexical AS (
    SELECT c.id,
           GREATEST(
               COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_or FROM tsq), 32), 0.0),
               COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_ws FROM tsq), 32), 0.0) * 1.5
           )::float8 AS lex_score,
           ROW_NUMBER() OVER (
               ORDER BY GREATEST(
                   COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_or FROM tsq), 32), 0.0),
                   COALESCE(ts_rank_cd(c.search_tsv, (SELECT query_ws FROM tsq), 32), 0.0) * 1.5
               ) DESC
           ) AS lex_rank
    FROM ai_knowledge_chunks c
    JOIN ai_knowledge_documents d ON d.id = c.document_id
    WHERE d.is_active = TRUE
      AND d.scope = 'GLOBAL'
      AND d.embedding_model = :embedding_model
      AND d.embedding_dim = :embedding_dim
      AND (
          ((SELECT query_or FROM tsq) IS NOT NULL AND c.search_tsv @@ (SELECT query_or FROM tsq))
          OR c.search_tsv @@ (SELECT query_ws FROM tsq)
      )
    ORDER BY lex_score DESC
    LIMIT :candidate_k
),
fused AS (
    SELECT
        COALESCE(dn.id, lx.id) AS id,
        COALESCE(dn.similarity, (1.0 - (c.embedding <=> CAST(:query_vec AS vector)))::float8) AS similarity,
        COALESCE(lx.lex_score, 0.0) AS lexical_score,
        (
            CASE WHEN dn.dense_rank IS NOT NULL THEN 1.0 / (CAST(:rrf_k AS float8) + dn.dense_rank) ELSE 0.0 END +
            CASE WHEN lx.lex_rank IS NOT NULL AND lx.lex_score >= CAST(:lex_min_rank AS float8) THEN 1.0 / (CAST(:rrf_k AS float8) + lx.lex_rank) ELSE 0.0 END
        )::float8 AS rrf_score
    FROM dense dn
    FULL OUTER JOIN lexical lx ON lx.id = dn.id
    JOIN ai_knowledge_chunks c ON c.id = COALESCE(dn.id, lx.id)
)
SELECT d.document_code, d.title, d.version, c.section_heading,
       c.page_start, c.page_end, c.content, c.content_sha256,
       f.similarity, f.lexical_score, f.rrf_score, d.page_count
FROM fused f
JOIN ai_knowledge_chunks c ON c.id = f.id
JOIN ai_knowledge_documents d ON d.id = c.document_id
WHERE (f.similarity >= CAST(:dense_min_sim AS float8))
   OR (f.lexical_score >= CAST(:lex_min_rank AS float8) AND f.similarity >= CAST(:lex_sim_floor AS float8))
ORDER BY f.rrf_score DESC, f.similarity DESC
LIMIT :fetch_limit
"""


@dataclass(frozen=True)
class RetrievedChunk:
    document_code: str
    document_title: str
    version: str
    section_heading: str | None
    page_start: int
    page_end: int
    content: str
    content_sha256: str
    similarity: float
    lexical_score: float = 0.0
    rrf_score: float = 0.0
    document_page_count: int | None = None


def extract_lexical_terms(question: str) -> list[str]:
    """Pick up to 24 search terms. ASCII only, like Rust, so accented letters split words."""
    terms: list[str] = []
    for raw in re.split(r"[^A-Za-z0-9_-]", question):
        term = raw.strip("-_").lower()
        if len(term) < 3 or term in STOP_WORDS or term in terms:
            continue
        terms.append(term)
        if len(terms) >= _MAX_TERMS:
            break
    return terms


def build_or_tsquery(question: str) -> str | None:
    """Terms contain only [a-z0-9_-], so quoting them is safe."""
    return " | ".join(f"'{term}'" for term in extract_lexical_terms(question)) or None


def _significant_lines(content: str) -> set[str]:
    # Rust measures this length in UTF-8 bytes, and splits on "\n" only.
    lines = (trim(line) for line in content.split("\n"))
    return {line for line in lines if len(line.encode("utf-8")) >= _MIN_LINE_BYTES}


def is_near_duplicate(selected: list[RetrievedChunk], candidate: RetrievedChunk) -> bool:
    """True when at least 80% of the lines appear in a kept chunk of the same section."""
    lines = _significant_lines(candidate.content)
    if len(lines) < _MIN_LINES:
        return False
    return any(
        len(lines & _significant_lines(existing.content)) / len(lines) >= _DUPLICATE_RATIO
        for existing in selected
        if existing.document_code == candidate.document_code
        and existing.section_heading == candidate.section_heading
    )


def select_with_doc_diversity(
    candidates: list[RetrievedChunk], top_k: int, max_context_chars: int, max_per_doc: int
) -> list[RetrievedChunk]:
    """Prefer at most `max_per_doc` chunks per document, then fill any slots left."""
    selected: list[RetrievedChunk] = []
    deferred: list[RetrievedChunk] = []
    per_doc: dict[str, int] = {}
    total_chars = 0

    def fits(chunk: RetrievedChunk) -> bool:
        return not selected or total_chars + len(chunk.content) <= max_context_chars

    for chunk in candidates:
        if len(selected) >= top_k:
            break
        count = per_doc.get(chunk.document_code, 0)
        if count >= max_per_doc:
            deferred.append(chunk)
        elif fits(chunk):
            total_chars += len(chunk.content)
            per_doc[chunk.document_code] = count + 1
            selected.append(chunk)

    for chunk in deferred:
        if len(selected) >= top_k:
            break
        if fits(chunk):
            total_chars += len(chunk.content)
            selected.append(chunk)

    return selected


def deduplicate(rows: list[RetrievedChunk]) -> list[RetrievedChunk]:
    seen: set[str] = set()
    kept: list[RetrievedChunk] = []
    for chunk in rows:
        if chunk.content_sha256 in seen:
            continue
        seen.add(chunk.content_sha256)
        if not is_near_duplicate(kept, chunk):
            kept.append(chunk)
    return kept


def retrieve_chunks(
    engine: Engine,
    query_embedding: list[float],
    question: str,
    *,
    embedding_model: str,
    embedding_dim: int,
    top_k: int,
    config: RetrievalConfig,
    deadline: Deadline,
) -> list[RetrievedChunk]:
    params = {
        "query_vec": "[" + ",".join(repr(to_f32(value)) for value in query_embedding) + "]",
        "or_tsquery": build_or_tsquery(question),
        "question": question,
        "embedding_model": embedding_model,
        "embedding_dim": embedding_dim,
        "candidate_k": min(max(config.candidate_k, top_k * 2), 100),
        "rrf_k": config.rrf_k,
        "lex_min_rank": config.lexical_min_rank,
        "dense_min_sim": config.dense_min_similarity,
        "lex_sim_floor": config.lexical_sim_floor,
        "fetch_limit": min(top_k * 2, 40),
    }
    rows = fetch_all(engine, text(HYBRID_SQL), params, deadline)
    return select_with_doc_diversity(
        deduplicate([RetrievedChunk(*row) for row in rows]),
        top_k,
        config.max_context_chars,
        3 if top_k >= 4 else top_k,
    )
