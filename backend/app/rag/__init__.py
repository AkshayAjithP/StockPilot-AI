"""Python RAG: an equivalent alternative to the Rust service in `ai-service/`.

Read-only. Retrieval, prompt and refusal rules deliberately mirror the Rust code;
`tests/test_rag_rust_parity.py` fails if the two drift apart.
"""

from app.rag.errors import RagError
from app.rag.service import AskResult, answer_question, known_secrets

__all__ = ["AskResult", "RagError", "answer_question", "known_secrets"]
