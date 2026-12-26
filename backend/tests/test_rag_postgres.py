"""Runs the real query as the read-only user. Never writes.

Set PY_RAG_TEST_DATABASE_URL to a database that holds the ingested knowledge PDFs.
"""

import json
import os

import pytest
from sqlalchemy import text

from app.rag.config import RetrievalConfig
from app.rag.database import build_rag_engine, fetch_all
from app.rag.deadline import Deadline
from app.rag.errors import RagFailedError, RagTimeoutError
from app.rag.retriever import retrieve_chunks

DB_URL = os.environ.get("PY_RAG_TEST_DATABASE_URL")
MODEL = "openai/text-embedding-3-small"

pytestmark = pytest.mark.skipif(not DB_URL, reason="PY_RAG_TEST_DATABASE_URL is not set.")


@pytest.fixture(scope="module")
def engine():
    engine = build_rag_engine(DB_URL)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def stored(engine):
    """One stored chunk per document, with its embedding."""
    rows = fetch_all(
        engine,
        text(
            "SELECT DISTINCT ON (d.document_code) d.document_code, c.section_heading,"
            " c.content_sha256, c.embedding::text"
            " FROM ai_knowledge_chunks c JOIN ai_knowledge_documents d ON d.id = c.document_id"
            " WHERE d.is_active AND d.scope = 'GLOBAL' AND c.token_estimate > 100"
            " ORDER BY d.document_code, c.chunk_index"
        ),
        {},
        Deadline(10),
    )
    assert rows, "The test database holds no knowledge chunks."
    return [(code, heading, sha, json.loads(vector)) for code, heading, sha, vector in rows]


def retrieve(engine, vector, question, model=MODEL, dim=1536, top_k=6, **config):
    return retrieve_chunks(
        engine, vector, question, embedding_model=model, embedding_dim=dim, top_k=top_k,
        config=RetrievalConfig(**config), deadline=Deadline(10),
    )


def test_user_can_only_read_the_two_knowledge_tables(engine):
    rows = fetch_all(
        engine,
        text(
            "SELECT c.relname, has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')"
            " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm')"
            " AND has_table_privilege(c.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE')"
            " ORDER BY 1"
        ),
        {},
        Deadline(10),
    )
    assert [tuple(row) for row in rows] == [
        ("ai_knowledge_chunks", False),
        ("ai_knowledge_documents", False),
    ]


def test_transactions_are_read_only(engine):
    rows = fetch_all(engine, text("SHOW transaction_read_only"), {}, Deadline(10))
    assert rows[0][0] == "on"


def test_each_document_is_found_by_its_own_embedding(engine, stored):
    for code, heading, sha, vector in stored:
        hits = retrieve(engine, vector, heading or "overview")
        assert 1 <= len(hits) <= 6
        match = next(hit for hit in hits if hit.content_sha256 == sha)
        assert match.document_code == code
        assert match.similarity == pytest.approx(1.0, abs=1e-5)
        # Later slots may be backfilled out of order, but the best chunk always comes first.
        assert hits[0].rrf_score == max(hit.rrf_score for hit in hits)


def test_keyword_search_contributes(engine, stored):
    hits = retrieve(engine, stored[0][3], "track_batches track_serials track_expiry", top_k=20,
                    lexical_sim_floor=0.0)
    assert any(hit.lexical_score > 0 for hit in hits)


def test_question_without_search_terms_still_works(engine, stored):
    assert retrieve(engine, stored[0][3], "what is the?")


def test_other_model_or_size_finds_nothing(engine, stored):
    assert retrieve(engine, stored[0][3], "roles", model="other/model") == []
    assert retrieve(engine, stored[0][3], "roles", dim=1535) == []


def test_thresholds_exclude_unrelated_vectors(engine, stored):
    opposite = [-value for value in stored[0][3]]
    assert retrieve(engine, opposite, "zzzz qqqq") == []


def test_slow_query_is_stopped(engine):
    with pytest.raises(RagTimeoutError):
        fetch_all(engine, text("SELECT pg_sleep(5)"), {}, Deadline(0.3))


def test_errors_do_not_repeat_the_question(engine):
    with pytest.raises(RagFailedError) as caught:
        fetch_all(
            engine, text("SELECT CAST(:question AS int)"), {"question": "private"}, Deadline(5)
        )
    assert "[SQL parameters hidden" in str(caught.value.__cause__)
