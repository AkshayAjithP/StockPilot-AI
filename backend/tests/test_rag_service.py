import threading
import time

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import QueuePool

from app.rag import service as rag_service
from app.rag.config import RagConfig, RetrievalConfig
from app.rag.errors import (
    RagBusyError,
    RagFailedError,
    RagInvalidQuestionError,
    RagTimeoutError,
)
from app.rag.prompt import INSUFFICIENT_EVIDENCE_MESSAGE
from app.rag.retriever import RetrievedChunk
from app.rag.service import RagService
from app.services.audit_service import request_id_var

CONFIG = RagConfig(
    database_url="postgresql+psycopg://reader:secret@127.0.0.1:1/none",
    openrouter_api_key="key",
    openrouter_base_url="http://127.0.0.1:1",
    embedding_model="emb",
    embedding_dim=2,
    chat_model="llm",
    retrieval=RetrievalConfig(),
)
CHUNK = RetrievedChunk("SP-KB-01", "Overview", "1.0", "3.3 Roles", 4, 4, "Four roles.", "sha", 0.9)


class FakeClient:
    def __init__(self, reply="Four roles [SP-KB-01, v1.0, p. 4]."):
        self.reply = reply
        self.chat_calls = 0
        self.on_embed = lambda: None
        self.on_chat = lambda: None

    def embed(self, _text, *, model, dimensions, deadline):
        self.on_embed()
        return [0.0] * dimensions

    def chat(self, _messages, *, model, deadline):
        self.chat_calls += 1
        self.on_chat()
        return self.reply


@pytest.fixture()
def client():
    return FakeClient()


@pytest.fixture()
def make(monkeypatch, client):
    """Build a service whose retrieval returns the given chunks."""
    services = []

    def _make(chunks=(CHUNK,), **options):
        seen = []

        def retrieve(_engine, _embedding, _question, **kwargs):
            seen.append(kwargs)
            return list(chunks)

        monkeypatch.setattr(rag_service, "retrieve_chunks", retrieve)
        service = RagService(CONFIG, client=client, **options)
        service.retrievals = seen
        services.append(service)
        return service

    yield _make
    for service in services:
        service.close()


def wait_until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "condition not reached"
        time.sleep(0.005)


def test_grounded_answer(make):
    result = make().ask("  What roles exist? ")
    assert result.grounded and not result.insufficient_evidence
    assert result.citations[0].document_code == "SP-KB-01"
    assert (result.embedding_model, result.chat_model) == ("emb", "llm")


def test_nothing_found_skips_the_chat_model(make, client):
    result = make(chunks=()).ask("Pasta recipe?")
    assert result.answer == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result.insufficient_evidence and not result.grounded
    assert result.citations == [] and client.chat_calls == 0


def test_refusal_keeps_citations_like_rust(make, client):
    client.reply = "The document does not provide enough information."
    result = make().ask("What?")
    assert result.insufficient_evidence and not result.grounded
    assert len(result.citations) == 1


@pytest.mark.parametrize("question", ["", " \n ", "x" * 2001])
def test_invalid_question(make, question):
    with pytest.raises(RagInvalidQuestionError):
        make().ask(question)


@pytest.mark.parametrize(("given", "used"), [(None, 6), (0, 1), (3, 3), (99, 20)])
def test_top_k_default_and_limits(make, given, used):
    service = make()
    service.ask("What?", given)
    assert service.retrievals[0]["top_k"] == used


def test_request_id_reaches_the_worker(make, client):
    seen = []
    client.on_chat = lambda: seen.append(request_id_var.get())
    token = request_id_var.set("req-123")
    try:
        make().ask("What?")
    finally:
        request_id_var.reset(token)
    assert seen == ["req-123"]


def test_fourth_request_is_refused_and_slots_come_back(make, client):
    service = make()
    gate, started = threading.Event(), []
    client.on_embed = lambda: (started.append(1), gate.wait(5))
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(service.ask("What?"))) for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    try:
        wait_until(lambda: len(started) == 3)
        with pytest.raises(RagBusyError) as caught:
            service.ask("What?")
        assert caught.value.retry_after_seconds == 5
    finally:
        gate.set()
        for thread in threads:
            thread.join()
    assert len(results) == 3
    assert service.ask("What?").grounded


def test_slots_come_back_after_failures(make, client):
    service = make()

    def fail():
        raise RuntimeError("unexpected secret")

    client.on_chat = fail
    for _ in range(5):
        with pytest.raises(RagFailedError) as caught:
            service.ask("What?")
        assert "secret" not in str(caught.value)
        assert isinstance(caught.value.__cause__, RuntimeError)
    client.on_chat = lambda: None
    assert service.ask("What?").grounded


def test_timeout_answers_on_time_but_holds_the_slot_until_the_worker_stops(make, client):
    service = make(budget_seconds=0.15)
    gate = threading.Event()
    client.on_embed = lambda: gate.wait(5)
    try:
        for _ in range(3):
            began = time.monotonic()
            with pytest.raises(RagTimeoutError):
                service.ask("What?")
            assert time.monotonic() - began < 1.0
        with pytest.raises(RagBusyError):
            service.ask("What?")
    finally:
        gate.set()
    client.on_embed = lambda: None

    def free():
        try:
            return service.ask("What?").grounded
        except RagBusyError:
            return False

    wait_until(free)


def test_no_connection_is_held_during_model_calls(client):
    engine = create_engine(
        "sqlite://", poolclass=QueuePool, connect_args={"check_same_thread": False}
    )
    held = {"used": False}
    event.listen(engine, "checkout", lambda *_args: held.update(used=True))

    client.on_embed = lambda: held.update(embed=engine.pool.checkedout())
    client.on_chat = lambda: held.update(chat=engine.pool.checkedout())

    # Runs the real retrieval function; only the PostgreSQL statements are replaced.
    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def _replace(_conn, _cursor, statement, _params, _context, _many):
        if "ai_knowledge_chunks" not in statement:
            return "SELECT 1", ()
        held["query"] = engine.pool.checkedout()
        row = "'SP-KB-01','T','1.0','H',4,4,'Four roles.','sha',0.9,0.1,0.03"
        return f"SELECT {row}", ()

    service = RagService(CONFIG, engine=engine, client=client)
    try:
        assert service.ask("What roles exist?").grounded
    finally:
        service.close()
    assert held == {"used": True, "embed": 0, "query": 1, "chat": 0}


def test_database_failure_hides_connection_details(client):
    service = RagService(CONFIG, client=client)  # Nothing listens on this port.
    try:
        with pytest.raises(RagFailedError) as caught:
            service.ask("my private question")
    finally:
        service.close()
    assert caught.value.reason == "database_error"
    assert isinstance(caught.value.__cause__, OperationalError)
    assert "secret" not in str(caught.value.__cause__)
    assert "private question" not in str(caught.value.__cause__)
