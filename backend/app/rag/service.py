"""Runs one question within a fixed time budget, at most three at a time."""

import contextvars
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from sqlalchemy import Engine

from app.rag.config import RagConfig, load_config
from app.rag.database import build_rag_engine
from app.rag.deadline import Deadline
from app.rag.errors import (
    RagBusyError,
    RagError,
    RagFailedError,
    RagInvalidQuestionError,
    RagTimeoutError,
)
from app.rag.openrouter import OpenRouterClient
from app.rag.prompt import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    Citation,
    build_citations,
    build_messages,
    is_refusal_response,
    validate_inline_citations,
)
from app.rag.retriever import retrieve_chunks
from app.rag.text import trim

MAX_CONCURRENT_REQUESTS = 3
# Leaves about 5 of the 30 seconds for sign-in and sending the response.
REQUEST_BUDGET_SECONDS = 25.0
MAX_QUESTION_LEN = 2000


@dataclass(frozen=True)
class AskResult:
    answer: str
    grounded: bool
    insufficient_evidence: bool
    citations: list[Citation]
    embedding_model: str
    chat_model: str


class RagService:
    def __init__(
        self,
        config: RagConfig,
        *,
        engine: Engine | None = None,
        client: OpenRouterClient | None = None,
        budget_seconds: float = REQUEST_BUDGET_SECONDS,
    ) -> None:
        self._config = config
        self._engine = engine or build_rag_engine(config.database_url)
        self._client = client or OpenRouterClient(
            config.openrouter_base_url, config.openrouter_api_key
        )
        self._budget_seconds = budget_seconds
        self._slots = threading.BoundedSemaphore(MAX_CONCURRENT_REQUESTS)
        self._workers = ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT_REQUESTS, thread_name_prefix="python-rag"
        )

    @property
    def secrets(self) -> list[str]:
        return self._config.secrets

    def ask(self, question: str, top_k: int | None = None) -> AskResult:
        deadline = Deadline(self._budget_seconds)
        trimmed = trim(question)
        if not trimmed:
            raise RagInvalidQuestionError("question_empty")
        if len(trimmed) > MAX_QUESTION_LEN:
            raise RagInvalidQuestionError("question_too_long")
        chunk_count = min(max(self._config.retrieval.top_k if top_k is None else top_k, 1), 20)

        if not self._slots.acquire(blocking=False):
            raise RagBusyError("all_slots_in_use")
        try:
            # The copied context carries the request ID into the worker thread.
            future = self._workers.submit(
                contextvars.copy_context().run, self._work, trimmed, chunk_count, deadline
            )
        except BaseException:
            self._slots.release()
            raise
        try:
            return future.result(timeout=deadline.remaining())
        except TimeoutError:
            # A running worker keeps its slot until it really stops.
            if future.cancel():
                self._slots.release()
            raise RagTimeoutError("budget_exhausted") from None

    def _work(self, question: str, top_k: int, deadline: Deadline) -> AskResult:
        try:
            return self._answer(question, top_k, deadline)
        except RagError:
            raise
        except Exception as exc:
            raise RagFailedError("unexpected_error") from exc
        finally:
            self._slots.release()

    def _answer(self, question: str, top_k: int, deadline: Deadline) -> AskResult:
        config = self._config
        embedding = self._client.embed(
            question,
            model=config.embedding_model,
            dimensions=config.embedding_dim,
            deadline=deadline,
        )
        # The connection goes back to the pool before the chat model is called.
        chunks = retrieve_chunks(
            self._engine,
            embedding,
            question,
            embedding_model=config.embedding_model,
            embedding_dim=config.embedding_dim,
            top_k=top_k,
            config=config.retrieval,
            deadline=deadline,
        )
        if chunks:
            raw_answer = self._client.chat(
                build_messages(question, chunks), model=config.chat_model, deadline=deadline
            )
            validated = validate_inline_citations(raw_answer, chunks)
            answer = validated.answer
            insufficient = is_refusal_response(answer)
        else:
            answer = INSUFFICIENT_EVIDENCE_MESSAGE
            insufficient = True
        return AskResult(
            answer=answer,
            grounded=not insufficient,
            insufficient_evidence=insufficient,
            citations=build_citations(chunks),
            embedding_model=config.embedding_model,
            chat_model=config.chat_model,
        )

    def close(self) -> None:
        self._workers.shutdown(wait=True)
        self._engine.dispose()


_service: RagService | None = None
_service_lock = threading.Lock()


def get_service() -> RagService:
    """Create the service on first use. Settings errors are not remembered."""
    global _service
    with _service_lock:
        if _service is None:
            _service = RagService(load_config())
        return _service


def known_secrets() -> list[str]:
    """Secrets in use, for redacting logs. Empty until the service has been created."""
    service = _service
    return service.secrets if service else []


def reset_service() -> None:
    """Drop the shared service (used by tests)."""
    global _service
    with _service_lock:
        service, _service = _service, None
    if service is not None:
        service.close()


def answer_question(question: str, top_k: int | None = None) -> AskResult:
    try:
        return get_service().ask(question, top_k)
    except RagError:
        raise
    except Exception as exc:  # For example, the service itself could not be created.
        raise RagFailedError("unexpected_error") from exc
