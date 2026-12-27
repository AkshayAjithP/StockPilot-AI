"""Fails when the Python copy no longer matches the Rust source. Only reads files."""

import re
from pathlib import Path

import pytest

from app.rag import openrouter, prompt, retriever, service
from app.rag.config import _RagEnv

RUST_SRC = Path(__file__).resolve().parents[2] / "ai-service" / "src"

pytestmark = pytest.mark.skipif(not RUST_SRC.is_dir(), reason="Rust source is not available.")


def rust(path: str) -> str:
    return (RUST_SRC / path).read_text(encoding="utf-8")


def find(pattern: str, source: str) -> str:
    match = re.search(pattern, source, re.DOTALL)
    assert match, f"Not found in the Rust source: {pattern}"
    return match.group(1)


def squash(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def test_prompt_and_fixed_answer():
    source = rust("rag/prompt.rs")
    assert prompt.SYSTEM_GROUNDING_PROMPT == find(
        r'SYSTEM_GROUNDING_PROMPT: &str = "\\\n(.*?)";', source
    ).replace(r'\"', '"')
    assert prompt.INSUFFICIENT_EVIDENCE_MESSAGE == find(
        r'INSUFFICIENT_EVIDENCE_MESSAGE: &str =\s*"(.*?)";', source
    )


def test_refusal_phrases():
    block = find(r"REFUSAL_PATTERNS: &\[&str\] = &\[(.*?)\];", rust("rag/service.rs"))
    assert list(prompt.REFUSAL_PATTERNS) == re.findall(r'"(.*?)"', block)


def test_stop_words():
    block = find(r"STOP_WORDS: &\[&str\] = &\[(.*?)\];", rust("rag/retriever.rs"))
    assert retriever.STOP_WORDS == set(re.findall(r'"(.*?)"', block))


def test_retrieval_sql():
    source = rust("rag/retriever.rs")
    rust_sql = find(r'query_as\(\s*"(WITH tsq.*?LIMIT \$11)"', source).replace("\\\n", "\n")

    names = [
        "query_vec", "embedding_model", "embedding_dim", "candidate_k", "or_tsquery", "question",
        "rrf_k", "lex_min_rank", "dense_min_sim", "lex_sim_floor", "fetch_limit",
    ]
    # Rust binds in this order, so $1 is query_vec and $11 is fetch_limit.
    bound = re.findall(r"\.bind\((\w+)", source[: source.index("fetch_all")])
    assert bound == names

    python_sql = re.sub(r"CAST\((:\w+) AS \w+\)", r"\1", retriever.HYBRID_SQL)
    for number, name in enumerate(names, start=1):
        python_sql = re.sub(rf":{name}\b", f"${number}", python_sql)
    assert squash(python_sql) == squash(rust_sql.replace("$5::text", "$5"))


def test_defaults_and_ranges():
    source = rust("config.rs")
    for name in ("rag_embedding_model", "rag_chat_model", "openrouter_base_url"):
        default = find(rf'get\("{name.upper()}"\).*?unwrap_or_else\(\|\| "(.*?)"', source)
        assert _RagEnv.model_fields[name].default == default, name
    for name in (
        "rag_embedding_dim", "rag_top_k", "rag_min_similarity", "rag_candidate_k",
        "rag_lexical_sim_floor", "rag_lexical_min_rank", "rag_rrf_k", "rag_max_context_chars",
    ):
        block = find(rf'(get\("{name.upper()}"\).*?_ => [\d.]+,)', source)
        assert _RagEnv.model_fields[name].default == float(find(r"_ => ([\d.]+),", block)), name
        limits = re.search(r"\(([\d.]+?)\.\.=([\d.]+)\)", block)
        low, high = limits.groups() if limits else (
            find(r"[a-z] >=? (\d+)", block), find(r"[a-z] <= (\d+)", block)
        )
        if "> 0 &&" in block:
            low = "1"
        bounds = {type(m).__name__: m for m in _RagEnv.model_fields[name].metadata}
        assert (bounds["Ge"].ge, bounds["Le"].le) == (float(low), float(high)), name


def test_limits():
    assert service.MAX_QUESTION_LEN == int(
        find(r"MAX_QUESTION_LEN: usize = (\d+)", rust("rag/service.rs"))
    )
    client = rust("openrouter.rs")
    assert openrouter.EMBEDDING_RETRIES == int(find(r"DEFAULT_MAX_RETRIES: u32 = (\d+)", client))
    assert openrouter.CHAT_RETRIES == int(find(r"max_retries: (\d+),", client))
    assert "temperature: 0.1," in client
