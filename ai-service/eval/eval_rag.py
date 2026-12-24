#!/usr/bin/env python3
"""Reusable RAG retrieval evaluation script for StockPilot AI.

Modes:
  baseline — exact pre-change dense-only retrieval (top_k=6, min_similarity=0.35)
  hybrid   — dense pgvector + PostgreSQL FTS combined via Reciprocal Rank Fusion

Reads ai-service/.env without printing any secrets.
Runs strictly read-only SQL against local Docker PostgreSQL (stockpilot_dev).
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = ROOT / "eval" / "rag_eval_dataset.json"
ENV_PATH = ROOT / ".env"


def load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def embed_texts(env: dict[str, str], texts: list[str]) -> list[list[float]]:
    base_url = env.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
    model = env.get("RAG_EMBEDDING_MODEL", "openai/text-embedding-3-small")
    api_key = env["OPENROUTER_API_KEY"]
    req = urllib.request.Request(
        f"{base_url}/embeddings",
        data=json.dumps({"model": model, "input": texts}).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return [row["embedding"] for row in sorted(payload["data"], key=lambda x: x["index"])]


def run_psql(sql: str) -> str:
    proc = subprocess.run(
        [
            "docker", "exec", "-i", "stockpilot-postgres-dev",
            "sh", "-c",
            'psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-stockpilot_dev}" -t -A',
        ],
        input=sql,
        text=True,
        capture_output=True,
        check=True,
    )
    return proc.stdout.strip()


def sql_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def retrieve_baseline(vec: list[float], model: str, dim: int, top_k: int, min_sim: float) -> list[dict]:
    vec_lit = "[" + ",".join(f"{x:.8f}" for x in vec) + "]"
    fetch_limit = min(max(top_k, 1) * 2, 40)
    sql = f"""
    SELECT json_agg(row_to_json(t)) FROM (
      SELECT d.document_code, c.chunk_index, c.page_start, c.page_end,
             COALESCE(c.section_heading, '') AS section_heading,
             (1.0 - (c.embedding <=> '{vec_lit}'::vector))::float8 AS similarity,
             0.0::float8 AS lexical_score,
             (1.0 - (c.embedding <=> '{vec_lit}'::vector))::float8 AS score,
             c.content
      FROM ai_knowledge_chunks c
      JOIN ai_knowledge_documents d ON d.id = c.document_id
      WHERE d.is_active = TRUE
        AND d.scope = 'GLOBAL'
        AND d.embedding_model = {sql_quote(model)}
        AND d.embedding_dim = {dim}
      ORDER BY c.embedding <=> '{vec_lit}'::vector ASC
      LIMIT {fetch_limit}
    ) t;
    """
    raw = run_psql(sql)
    if not raw or raw == "":
        return []
    rows = json.loads(raw) or []
    out = [r for r in rows if r["similarity"] >= min_sim]
    return out[:top_k]


def retrieve_hybrid(
    vec: list[float],
    question: str,
    model: str,
    dim: int,
    top_k: int,
    candidate_k: int,
    dense_min_sim: float,
    lex_sim_floor: float,
    min_rrf_score: float,
    rrf_k: float,
    lexical_min_rank: float,
) -> list[dict]:
    vec_lit = "[" + ",".join(f"{x:.8f}" for x in vec) + "]"
    q_sql = sql_quote(question)
    # Build an OR-based tsquery of meaningful terms so natural-language questions match exact technical terms
    sql = f"""
    WITH q_terms AS (
      SELECT string_agg(DISTINCT quote_literal(w), ' | ') AS qtext
      FROM (
        SELECT lower(m[1]) AS w
        FROM regexp_matches({q_sql}, '([A-Za-z][A-Za-z0-9_.-]{{2,}}|[0-9]{{3}})', 'g') AS m
      ) raw_w
      WHERE w NOT IN (
        'the','and','for','with','that','this','from','what','how','why','when','where','who',
        'are','was','were','will','would','could','should','can','does','did','not','has','have',
        'had','been','into','about','their','there','them','then','than','they','you','your',
        'our','its','any','all','also','such','each','only','more','most','some','which','while',
        'using','used','use','does','stockpilot','valid','returns','return','saved','rejected'
      )
    ),
    tsq AS (
      SELECT CASE
        WHEN (SELECT qtext FROM q_terms) IS NOT NULL AND length((SELECT qtext FROM q_terms)) > 0
        THEN to_tsquery('english', (SELECT qtext FROM q_terms))
        ELSE NULL::tsquery
      END AS query_or,
      websearch_to_tsquery('english', {q_sql}) AS query_ws
    ),
    dense AS (
      SELECT c.id,
             (1.0 - (c.embedding <=> '{vec_lit}'::vector))::float8 AS similarity,
             ROW_NUMBER() OVER (ORDER BY c.embedding <=> '{vec_lit}'::vector ASC) AS dense_rank
      FROM ai_knowledge_chunks c
      JOIN ai_knowledge_documents d ON d.id = c.document_id
      WHERE d.is_active = TRUE
        AND d.scope = 'GLOBAL'
        AND d.embedding_model = {sql_quote(model)}
        AND d.embedding_dim = {dim}
      ORDER BY c.embedding <=> '{vec_lit}'::vector ASC
      LIMIT {candidate_k}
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
        AND d.embedding_model = {sql_quote(model)}
        AND d.embedding_dim = {dim}
        AND (
          ((SELECT query_or FROM tsq) IS NOT NULL AND c.search_tsv @@ (SELECT query_or FROM tsq))
          OR c.search_tsv @@ (SELECT query_ws FROM tsq)
        )
      ORDER BY lex_score DESC
      LIMIT {candidate_k}
    ),
    fused AS (
      SELECT
        COALESCE(dn.id, lx.id) AS id,
        COALESCE(dn.similarity, (1.0 - (c.embedding <=> '{vec_lit}'::vector))::float8) AS similarity,
        COALESCE(lx.lex_score, 0.0) AS lexical_score,
        (
          CASE WHEN dn.dense_rank IS NOT NULL THEN 1.0 / ({rrf_k} + dn.dense_rank) ELSE 0.0 END
          + CASE WHEN lx.lex_rank IS NOT NULL AND lx.lex_score >= {lexical_min_rank} THEN 1.0 / ({rrf_k} + lx.lex_rank) ELSE 0.0 END
        )::float8 AS rrf_score
      FROM dense dn
      FULL OUTER JOIN lexical lx ON lx.id = dn.id
      JOIN ai_knowledge_chunks c ON c.id = COALESCE(dn.id, lx.id)
    )
    SELECT json_agg(row_to_json(t)) FROM (
      SELECT d.document_code, c.chunk_index, c.page_start, c.page_end,
             COALESCE(c.section_heading, '') AS section_heading,
             f.similarity,
             f.lexical_score,
             f.rrf_score AS score,
             c.content
      FROM fused f
      JOIN ai_knowledge_chunks c ON c.id = f.id
      JOIN ai_knowledge_documents d ON d.id = c.document_id
      WHERE (f.similarity >= {dense_min_sim})
         OR (f.lexical_score >= {lexical_min_rank} AND f.similarity >= {lex_sim_floor})
      ORDER BY f.rrf_score DESC, f.similarity DESC
      LIMIT {top_k * 2}
    ) t;
    """
    raw = run_psql(sql)
    if not raw or raw == "":
        return []
    rows = json.loads(raw) or []
    # Match Rust select_with_doc_diversity: max 3 per document (when top_k >= 4), then backfill
    max_per_doc = 3 if top_k >= 4 else top_k
    selected: list[dict] = []
    deferred: list[dict] = []
    counts: dict[str, int] = {}
    for r in rows:
        if len(selected) >= top_k:
            break
        dc = r["document_code"]
        if counts.get(dc, 0) >= max_per_doc:
            deferred.append(r)
            continue
        counts[dc] = counts.get(dc, 0) + 1
        selected.append(r)
    for r in deferred:
        if len(selected) >= top_k:
            break
        selected.append(r)
    return selected


def keyword_hit(chunk: dict, keywords: list[str]) -> bool:
    if not keywords:
        return False
    blob = (chunk.get("section_heading", "") + "\n" + chunk.get("content", "")).lower()
    return any(kw.lower() in blob for kw in keywords)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "hybrid"], required=True)
    parser.add_argument("--top-k", type=int, default=6)
    parser.add_argument("--min-sim", type=float, default=0.35)
    parser.add_argument("--candidate-k", type=int, default=24)
    parser.add_argument("--dense-min-sim", type=float, default=0.35)
    parser.add_argument("--lex-sim-floor", type=float, default=0.20)
    parser.add_argument("--rrf-k", type=float, default=60.0)
    parser.add_argument("--min-rrf-score", type=float, default=0.0)
    parser.add_argument("--lexical-min-rank", type=float, default=0.08)
    args = parser.parse_args()

    env = load_env(ENV_PATH)
    model = env.get("RAG_EMBEDDING_MODEL", "openai/text-embedding-3-small")
    dim = int(env.get("RAG_EMBEDDING_DIM", "1536"))
    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    embeddings = embed_texts(env, [c["question"] for c in cases])

    in_scope = [c for c in cases if c["expect_answer"]]
    out_scope = [c for c in cases if not c["expect_answer"]]

    doc_recalls = []
    kw_recalls = []
    mrrs = []
    precisions = []
    oos_fp = 0

    print(f"=== MODE: {args.mode} (top_k={args.top_k}) ===")
    for case, vec in zip(cases, embeddings):
        if args.mode == "baseline":
            hits = retrieve_baseline(vec, model, dim, args.top_k, args.min_sim)
        else:
            hits = retrieve_hybrid(
                vec, case["question"], model, dim,
                args.top_k, args.candidate_k,
                args.dense_min_sim, args.lex_sim_floor, args.min_rrf_score, args.rrf_k, args.lexical_min_rank,
            )

        if not case["expect_answer"]:
            triggered = len(hits) > 0
            if triggered:
                oos_fp += 1
            status = "FP" if triggered else "OK(OOS)"
            top_info = f"{hits[0]['document_code']} p.{hits[0]['page_start']} sim={hits[0]['similarity']:.3f} lex={hits[0]['lexical_score']:.3f}" if hits else "none"
            print(f"[{case['id']}] {status:8s} hits={len(hits)} top=({top_info}) | {case['category']}")
            continue

        expected_docs = set(case["expected_docs"])
        got_docs = {h["document_code"] for h in hits}
        doc_recall = len(expected_docs & got_docs) / len(expected_docs) if expected_docs else 1.0
        doc_recalls.append(doc_recall)

        blob = "\n".join(h.get("section_heading", "") + "\n" + h.get("content", "") for h in hits).lower()
        found_kws = [kw for kw in case["expected_keywords"] if kw.lower() in blob]
        kw_recall = len(found_kws) / len(case["expected_keywords"]) if case["expected_keywords"] else 1.0
        kw_recalls.append(kw_recall)

        rr = 0.0
        relevant_count = 0
        for idx, h in enumerate(hits, start=1):
            is_rel = h["document_code"] in expected_docs and keyword_hit(h, case["expected_keywords"])
            if is_rel:
                relevant_count += 1
                if rr == 0.0:
                    rr = 1.0 / idx
        mrrs.append(rr)
        precisions.append(relevant_count / max(len(hits), 1))

        e03_note = ""
        if case.get("expected_pages"):
            ok_page = any(
                h["document_code"] in case["expected_pages"]
                and any(p >= h["page_start"] and p <= h["page_end"] for p in case["expected_pages"][h["document_code"]])
                for h in hits
            )
            e03_note = f" page_hit={ok_page}"

        status = "PASS" if doc_recall >= 1.0 and kw_recall >= 1.0 else "PART/FAIL"
        summary = ", ".join(f"{h['document_code']}:p{h['page_start']}({h['similarity']:.2f}/{h['lexical_score']:.2f})" for h in hits[:4])
        print(f"[{case['id']}] {status:9s} doc={doc_recall:.2f} kw={kw_recall:.2f} mrr={rr:.2f}{e03_note} | {summary}")

    print("\n--- SUMMARY ---")
    print(f"In-scope cases       : {len(in_scope)}")
    print(f"Doc Recall@{args.top_k}         : {sum(doc_recalls)/len(doc_recalls):.3f}")
    print(f"Keyword Recall@{args.top_k}     : {sum(kw_recalls)/len(kw_recalls):.3f}")
    print(f"Precision@{args.top_k}          : {sum(precisions)/len(precisions):.3f}")
    print(f"MRR                  : {sum(mrrs)/len(mrrs):.3f}")
    print(f"OOS false-positives  : {oos_fp}/{len(out_scope)} ({oos_fp/len(out_scope):.1%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
