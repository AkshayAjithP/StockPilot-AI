import json
import os
import socket
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from sqlalchemy.orm import sessionmaker

import app.api.routes.ai as ai_route
from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.session import get_db
from app.models import Company, User, UserRole
from app.rag.errors import RagBusyError, RagFailedError, RagTimeoutError, RagUnavailableError
from app.rag.prompt import Citation
from app.rag.service import AskResult, reset_service

URL = "/api/v1/ai/ask"
TOKEN = "internal-token-0123456789"
QUESTION = "Which warehouse stores Priya's confidential parts?"
CITATION = {
    "document_title": "Overview", "document_code": "SP-KB-01", "version": "1.0",
    "page_start": 4, "page_end": 4, "section_heading": "3.3 Roles", "similarity": 0.89,
}
RUST_ANSWER = {
    "answer": "From Rust.", "grounded": True, "insufficient_evidence": False,
    "citations": [CITATION], "embedding_model": "emb", "chat_model": "llm",
}
PYTHON_ANSWER = AskResult("From Python.", True, False, [Citation(**CITATION)], "emb", "llm")


@pytest.fixture()
def users(test_db_session):
    company = Company(id=uuid.uuid4(), code="ENG", name="Engine Co", slug="engine", is_active=True)
    test_db_session.add(company)
    test_db_session.flush()
    password_hash = hash_password("Pass123!@#")
    emails = {}
    for role in UserRole:
        emails[role.value] = f"{role.value}@engine.example.com"
        test_db_session.add(
            User(
                id=uuid.uuid4(), email=emails[role.value], full_name=role.value, role=role.value,
                password_hash=password_hash, is_active=True,
                company_id=None if role is UserRole.SUPERADMIN else company.id,
            )
        )
    test_db_session.commit()
    return emails


@pytest.fixture()
def sign_in(client, users):
    def _sign_in(role="company_admin"):
        reply = client.post(
            "/api/v1/auth/login", json={"email": users[role], "password": "Pass123!@#"}
        )
        assert reply.status_code == 200
        return {"X-CSRF-Token": reply.json()["csrf_token"], "X-Request-ID": "req-test-1"}

    return _sign_in


@pytest.fixture()
def engines(monkeypatch):
    """Replace both engines and record their calls."""
    calls = {"rust": [], "python": []}

    def rust(_settings, *, method, path, body=None):
        calls["rust"].append(body)
        return dict(RUST_ANSWER)

    def python(question, top_k=None):
        calls["python"].append((question, top_k))
        return PYTHON_ANSWER

    monkeypatch.setattr(ai_route, "_call_ai_service", rust)
    monkeypatch.setattr(ai_route, "ask_python_rag", python)
    return calls


@contextmanager
def rust_server(client, status=200, body=b"{}", drop=False):
    """A stand-in Rust service, reached over real HTTP."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            if drop:
                return
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    use_settings(client, ai_service_url=f"http://127.0.0.1:{server.server_port}")
    try:
        yield
    finally:
        server.shutdown()
        server.server_close()


def use_settings(client, **changes):
    values = {"environment": "test", "ai_internal_token": TOKEN, "_env_file": None, **changes}
    client.app.dependency_overrides[get_settings] = lambda: Settings(**values)


def ask(client, headers, **extra):
    return client.post(URL, json={"question": QUESTION, **extra}, headers=headers)


# --- Choosing an engine ---


def test_default_request_keeps_its_old_behaviour_plus_the_engine_name(client, sign_in, engines):
    reply = ask(client, sign_in(), top_k=4)
    assert reply.status_code == 200
    assert reply.json() == {**RUST_ANSWER, "rag_engine": "rust"}
    # Rust receives exactly what it did before, without the new field.
    assert engines == {"rust": [{"question": QUESTION, "top_k": 4}], "python": []}


def test_explicit_rust(client, sign_in, engines):
    assert ask(client, sign_in(), rag_engine="rust").json()["rag_engine"] == "rust"
    assert engines == {"rust": [{"question": QUESTION}], "python": []}


def test_python(client, sign_in, engines):
    reply = ask(client, sign_in(), rag_engine="python", top_k=3)
    assert reply.status_code == 200
    assert reply.json() == {**RUST_ANSWER, "answer": "From Python.", "rag_engine": "python"}
    assert engines == {"rust": [], "python": [(QUESTION, 3)]}


@pytest.mark.parametrize("value", ["", "Python", "go", None, 1, ["rust"]])
def test_invalid_engine_is_rejected(client, sign_in, engines, value):
    assert ask(client, sign_in(), rag_engine=value).status_code == 422
    assert engines == {"rust": [], "python": []}


@pytest.mark.parametrize("engine", ["rust", "python"])
def test_all_roles_sign_in_and_csrf(client, sign_in, engines, users, engine):
    assert ask(client, {}, rag_engine=engine).status_code == 401
    for role in users:
        headers = sign_in(role)
        assert ask(client, headers, rag_engine=engine).json()["rag_engine"] == engine
        assert ask(client, {}, rag_engine=engine).status_code == 403


@pytest.mark.parametrize("engine", ["rust", "python"])
def test_blank_question(client, sign_in, engines, engine):
    reply = client.post(URL, json={"question": "  ", "rag_engine": engine}, headers=sign_in())
    assert reply.status_code == 400
    assert engines == {"rust": [], "python": []}


@pytest.mark.parametrize("engine", ["rust", "python"])
def test_sign_in_connection_is_released_first(
    client, sign_in, test_db_session, monkeypatch, engine
):
    headers = sign_in()
    test_db_session.close()
    database = test_db_session.get_bind()
    sessions = sessionmaker(bind=database, expire_on_commit=False)

    def real_sessions():
        with sessions() as session:
            yield session

    client.app.dependency_overrides[get_db] = real_sessions
    held = []

    def rust(*_args, **_kwargs):
        held.append(database.pool.checkedout())
        return dict(RUST_ANSWER)

    def python(*_args):
        held.append(database.pool.checkedout())
        return PYTHON_ANSWER

    monkeypatch.setattr(ai_route, "_call_ai_service", rust)
    monkeypatch.setattr(ai_route, "ask_python_rag", python)
    assert ask(client, headers, rag_engine=engine).status_code == 200
    assert held == [0]


# --- Python failures ---


def test_python_disabled_affects_only_python(client, sign_in, monkeypatch, tmp_path, caplog):
    monkeypatch.chdir(tmp_path)  # Ignore the developer's own .env file.
    for name in list(os.environ):
        if name.upper().startswith(("PY_RAG_", "PYTHON_OPENROUTER_")):
            monkeypatch.delenv(name)
    reset_service()
    monkeypatch.setattr(ai_route, "_call_ai_service", lambda *_a, **_k: dict(RUST_ANSWER))
    headers = sign_in()

    reply = ask(client, headers, rag_engine="python")
    assert reply.status_code == 503
    assert reply.json() == {"detail": RagUnavailableError.public_message}
    assert "engine=python status=503 reason=disabled" in caplog.text

    monkeypatch.setenv("PY_RAG_ENABLED", "true")
    monkeypatch.setenv("RAG_TOP_K", "private-value")
    reply = ask(client, headers, rag_engine="python")
    assert reply.json() == {"detail": RagUnavailableError.public_message}
    assert "reason=invalid_settings: PYTHON_OPENROUTER_API_KEY, PY_RAG_DATABASE_URL" in caplog.text
    assert "private-value" not in caplog.text

    assert ask(client, headers).json()["rag_engine"] == "rust"
    assert client.get("/api/v1/auth/me").status_code == 200


@pytest.mark.parametrize(
    ("error", "status", "retry_after"),
    [
        (RagBusyError("all_slots_in_use"), 503, "5"),
        (RagFailedError("openrouter_status_402", detail=f"UPSTREAM {QUESTION}"), 503, None),
        (RagTimeoutError("budget_exhausted"), 504, None),
    ],
)
def test_python_failure_is_safe_logged_and_never_falls_back(
    client, sign_in, engines, monkeypatch, caplog, error, status, retry_after
):
    def fail(*_args):
        raise error

    monkeypatch.setattr(ai_route, "ask_python_rag", fail)
    reply = ask(client, sign_in(), rag_engine="python")
    assert reply.status_code == status
    assert reply.json() == {"detail": error.public_message}
    assert reply.headers.get("Retry-After") == retry_after
    assert engines["rust"] == []
    assert f"request_id=req-test-1 engine=python status={status} reason={error.reason}" in caplog.text
    assert ("UPSTREAM" in caplog.text) is bool(error.detail)
    assert "Priya" not in caplog.text


# --- Rust failures ---


@pytest.mark.parametrize(
    ("rust_status", "status", "message"),
    [
        (400, 400, "AI Assistant could not process this request."),
        (401, 502, "AI Assistant service returned an error."),
        (500, 502, "AI Assistant service returned an error."),
        (502, 503, "AI Assistant service is temporarily unavailable."),
        (503, 503, "AI Assistant service is temporarily unavailable."),
        (504, 504, "AI Assistant request timed out. Please try again."),
    ],
)
def test_rust_failure_is_safe_and_logged(
    client, sign_in, monkeypatch, caplog, rust_status, status, message
):
    monkeypatch.setattr(
        ai_route, "ask_python_rag", lambda *_a: pytest.fail("Must not fall back to Python.")
    )
    headers = sign_in()
    detail = f"UPSTREAM said no to {QUESTION} with {TOKEN} and sk-or-v1-abcdef"
    with rust_server(client, rust_status, json.dumps({"detail": detail}).encode()):
        reply = ask(client, headers)
    assert reply.status_code == status
    assert reply.json() == {"detail": message}
    line = next(r.getMessage() for r in caplog.records if "AI request failed" in r.getMessage())
    assert line.startswith(
        f"AI request failed request_id=req-test-1 engine=rust status={status} "
        f"reason=http_{rust_status} error=UPSTREAM said no to [redacted]"
    )
    for private in ("Priya", "confidential", TOKEN, "abcdef"):
        assert private not in caplog.text


@pytest.mark.parametrize("body", [b"", b"plain text", b"[]", b'{"detail": 5}'])
def test_unusual_rust_error_bodies(client, sign_in, body):
    headers = sign_in()
    with rust_server(client, 502, body):
        assert ask(client, headers).status_code == 503


@pytest.mark.parametrize(
    "options",
    [
        {"body": b"not json"},
        {"body": b"[]"},
        {"body": json.dumps({"answer": QUESTION}).encode()},
        {"drop": True},
    ],
)
def test_unusable_rust_answer_stays_a_500(client, sign_in, caplog, options):
    headers = sign_in()
    with rust_server(client, **options):
        reply = ask(client, headers)
    assert reply.status_code == 500
    assert reply.json() == {"detail": "AI Assistant service returned an error."}
    assert "engine=rust status=500 reason=invalid_response" in caplog.text
    assert "Priya" not in caplog.text


def test_rust_not_configured_or_unreachable(client, sign_in, caplog):
    headers = sign_in()
    use_settings(client, ai_internal_token="")
    reply = ask(client, headers)
    assert reply.status_code == 503
    assert reply.json() == {"detail": "AI Assistant service is not configured."}
    use_settings(client, ai_service_url="http://127.0.0.1:1")
    reply = ask(client, headers)
    assert reply.status_code == 503
    assert reply.json() == {"detail": "AI Assistant service is temporarily unavailable."}
    assert "reason=not_configured" in caplog.text and "reason=unreachable" in caplog.text


@pytest.mark.parametrize(
    "partial_reply", [b"", b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{"]
)
@pytest.mark.parametrize("endpoint", ["ask", "documents"])
def test_rust_accepts_but_never_finishes_replying(
    client, sign_in, caplog, endpoint, partial_reply
):
    headers = sign_in()
    received = []
    done = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as server:

        def accept_then_stall():
            peer, _ = server.accept()
            with peer:
                received.append(peer.recv(65536))
                peer.sendall(partial_reply)
                done.wait(10)

        thread = threading.Thread(target=accept_then_stall, daemon=True)
        thread.start()
        use_settings(
            client,
            ai_service_url=f"http://127.0.0.1:{server.getsockname()[1]}",
            ai_request_timeout_seconds=1,
        )
        if endpoint == "ask":
            reply = ask(client, headers)
        else:
            reply = client.get("/api/v1/ai/documents", headers=headers)
        done.set()
        thread.join()

    assert f"/internal/v1/{endpoint} HTTP".encode() in received[0]
    assert reply.status_code == 504
    assert reply.json() == {"detail": "AI Assistant request timed out. Please try again."}
    lines = [r.getMessage() for r in caplog.records if "AI request failed" in r.getMessage()]
    assert len(lines) == 1
    assert "request_id=req-test-1 engine=rust status=504 reason=timeout" in lines[0]
    assert "Priya" not in lines[0]
