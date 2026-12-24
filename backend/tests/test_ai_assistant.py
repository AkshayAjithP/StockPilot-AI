import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.api.routes.ai as ai_route
from app.core.config import Settings
from app.core.security import hash_password
from app.models import Company, User, UserRole


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _seed_all_roles(db: Session):
    pw = hash_password("Pass123!@#")
    c = Company(id=uuid.uuid4(), code="AI-CO", name="AI Test Co", slug="ai-co", is_active=True)
    db.add(c)
    db.flush()
    users = [
        User(id=uuid.uuid4(), email="ai.super@example.com", full_name="SA", password_hash=pw, role=UserRole.SUPERADMIN.value, company_id=None, is_active=True),
        User(id=uuid.uuid4(), email="ai.ca@example.com", full_name="CA", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c.id, is_active=True),
        User(id=uuid.uuid4(), email="ai.mgr@example.com", full_name="MGR", password_hash=pw, role=UserRole.WAREHOUSE_MANAGER.value, company_id=c.id, is_active=True),
        User(id=uuid.uuid4(), email="ai.staff@example.com", full_name="ST", password_hash=pw, role=UserRole.WAREHOUSE_STAFF.value, company_id=c.id, is_active=True),
    ]
    db.add_all(users)
    db.commit()
    return users


def test_ai_endpoints_require_auth_and_csrf(client: TestClient, test_db_session: Session):
    _, ca, _, _ = _seed_all_roles(test_db_session)

    # Unauthenticated rejected on all 3 endpoints
    assert client.post("/api/v1/ai/ask", json={"question": "What is StockPilot?"}).status_code == 401
    assert client.get("/api/v1/ai/documents").status_code == 401
    assert client.get("/api/v1/ai/documents/SP-KB-01").status_code == 401

    # Missing CSRF rejected on POST /api/v1/ai/ask
    _login(client, ca.email)
    no_csrf = client.post("/api/v1/ai/ask", json={"question": "What is StockPilot?"})
    assert no_csrf.status_code == 403


def test_ai_ask_all_roles_and_rust_forwarding(client: TestClient, test_db_session: Session, monkeypatch):
    users = _seed_all_roles(test_db_session)
    seen_calls: list[tuple[str, str, dict | None]] = []

    def fake_call(settings, *, method, path, body=None):
        seen_calls.append((method, path, body))
        if path == "/internal/v1/documents":
            return {
                "documents": [
                    {
                        "document_code": "SP-KB-01",
                        "title": "StockPilot System Overview",
                        "version": "1.0",
                        "scope": "GLOBAL",
                        "page_count": 30,
                        "chunk_count": 82,
                        "embedding_model": "openai/text-embedding-3-small",
                        "embedding_dim": 1536,
                    }
                ]
            }
        return {
            "answer": "StockPilot has four roles [SP-KB-01, v1.0, p. 4].",
            "grounded": True,
            "insufficient_evidence": False,
            "citations": [
                {
                    "document_title": "StockPilot System Overview",
                    "document_code": "SP-KB-01",
                    "version": "1.0",
                    "page_start": 4,
                    "page_end": 4,
                    "section_heading": "3.3 Roles",
                    "similarity": 0.89,
                }
            ],
            "embedding_model": "openai/text-embedding-3-small",
            "chat_model": "openai/gpt-4o-mini",
        }

    monkeypatch.setattr(ai_route, "_call_ai_service", fake_call)

    for u in users:
        csrf = _login(client, u.email)
        r_docs = client.get("/api/v1/ai/documents")
        assert r_docs.status_code == 200
        assert r_docs.json()["documents"][0]["document_code"] == "SP-KB-01"

        # Supply bogus company_id — backend must ignore it
        r_ask = client.post(
            "/api/v1/ai/ask",
            json={"question": "What roles exist?", "company_id": str(uuid.uuid4())},
            headers=csrf,
        )
        assert r_ask.status_code == 200, r_ask.text
        data = r_ask.json()
        assert data["grounded"] is True
        assert data["citations"][0]["document_code"] == "SP-KB-01"
        assert data["citations"][0]["page_start"] == 4

    # Verify company_id was NEVER forwarded to Rust
    ask_calls = [c for c in seen_calls if c[1] == "/internal/v1/ask"]
    assert len(ask_calls) == 4
    for _, _, body in ask_calls:
        assert "company_id" not in (body or {})


def test_ai_service_unconfigured_and_timeout_handling(client: TestClient, test_db_session: Session, monkeypatch):
    _, ca, _, _ = _seed_all_roles(test_db_session)
    csrf = _login(client, ca.email)

    # When AI_INTERNAL_TOKEN is blank, returns clean 503
    from fastapi import HTTPException
    monkeypatch.setattr(
        ai_route,
        "get_settings",
        lambda: Settings(ai_internal_token=""),
    )
    resp_unconf = client.post("/api/v1/ai/ask", json={"question": "Hello"}, headers=csrf)
    assert resp_unconf.status_code == 503

    # When Rust service times out, returns clean 504
    def fake_timeout(*_args, **_kwargs):
        raise HTTPException(status_code=504, detail="AI Assistant request timed out.")

    monkeypatch.setattr(ai_route, "_call_ai_service", fake_timeout)
    resp_timeout = client.post("/api/v1/ai/ask", json={"question": "Hello"}, headers=csrf)
    assert resp_timeout.status_code == 504


def test_ai_pdf_inline_streaming_and_allowlist(client: TestClient, test_db_session: Session):
    _, ca, _, _ = _seed_all_roles(test_db_session)
    _login(client, ca.email)

    r_pdf = client.get("/api/v1/ai/documents/SP-KB-01")
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert "inline" in r_pdf.headers["content-disposition"]
    assert r_pdf.headers["x-content-type-options"] == "nosniff"
    assert r_pdf.headers["x-frame-options"] == "SAMEORIGIN"
    assert r_pdf.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert r_pdf.content.startswith(b"%PDF-")

    # All four registered PDFs return valid inline PDFs with same-origin framing headers
    for code in ("SP-KB-01", "SP-KB-02", "SP-KB-03", "SP-KB-04"):
        r_doc = client.get(f"/api/v1/ai/documents/{code}")
        assert r_doc.status_code == 200
        assert r_doc.headers["content-type"] == "application/pdf"
        assert r_doc.headers["x-frame-options"] == "SAMEORIGIN"
        assert r_doc.headers["content-security-policy"] == "frame-ancestors 'self'"
        assert r_doc.content.startswith(b"%PDF-")

    # Attachment download mode
    r_dl = client.get("/api/v1/ai/documents/SP-KB-01?download=true")
    assert r_dl.status_code == 200
    assert r_dl.headers["content-type"] == "application/pdf"
    assert "attachment" in r_dl.headers["content-disposition"]
    assert "01-stockpilot-system-overview.pdf" in r_dl.headers["content-disposition"]
    assert r_dl.content.startswith(b"%PDF-")

    # Unknown document and traversal attempts rejected cleanly with 404
    assert client.get("/api/v1/ai/documents/SP-KB-99").status_code == 404
    assert client.get("/api/v1/ai/documents/..%2F..%2Fetc%2Fpasswd").status_code == 404


def test_ai_pdf_gcs_storage_backend_mocked(client: TestClient, test_db_session: Session, monkeypatch):
    import io
    import json
    import urllib.error
    import urllib.request
    from app.services.document_storage_service import (
        GcsDocumentStorageBackend,
        KNOWLEDGE_DOCUMENT_REGISTRY,
    )

    _, ca, _, _ = _seed_all_roles(test_db_session)
    _login(client, ca.email)

    from app.core.config import get_settings

    # Missing GCS bucket fails closed with 503 and does not leak internal details
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        document_storage_backend="gcs", document_storage_gcs_bucket=""
    )
    try:
        r_missing = client.get("/api/v1/ai/documents/SP-KB-01")
        assert r_missing.status_code == 503
        assert "not configured" in r_missing.json()["detail"].lower()

        # Mock metadata server + GCS alt=media download
        seen_urls: list[str] = []

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False

        def fake_urlopen(req, timeout=10):
            seen_urls.append(req.full_url)
            if "metadata.google.internal" in req.full_url:
                assert req.get_header("Metadata-flavor") == "Google"
                return _FakeResp(json.dumps({"access_token": "fake-token", "expires_in": 3600}).encode())
            assert "storage.googleapis.com" in req.full_url
            assert "my-private-bucket" in req.full_url
            assert "knowledge-base%2F01-stockpilot-system-overview.pdf" in req.full_url
            assert req.get_header("Authorization") == "Bearer fake-token"
            return _FakeResp(b"%PDF-1.4\n%fake gcs pdf\n")

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        backend = GcsDocumentStorageBackend(bucket="my-private-bucket", prefix="knowledge-base")
        data = backend.read_pdf(KNOWLEDGE_DOCUMENT_REGISTRY["SP-KB-01"])
        assert data.startswith(b"%PDF-1.4")
        assert len(seen_urls) == 2

        # GCS 404 maps to clean HTTP 404 without leaking bucket name
        def fake_404(req, timeout=10):
            if "metadata.google.internal" in req.full_url:
                return _FakeResp(json.dumps({"access_token": "fake-token", "expires_in": 3600}).encode())
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

        monkeypatch.setattr(urllib.request, "urlopen", fake_404)
        client.app.dependency_overrides[get_settings] = lambda: Settings(
            document_storage_backend="gcs",
            document_storage_gcs_bucket="secret-bucket-name",
        )
        r_404 = client.get("/api/v1/ai/documents/SP-KB-01")
        assert r_404.status_code == 404
        assert "secret-bucket-name" not in r_404.text
    finally:
        client.app.dependency_overrides.pop(get_settings, None)


def test_ai_service_oidc_iam_auth_caching_local_and_failure(monkeypatch):
    import base64
    import io
    import json
    import time
    import urllib.error
    import urllib.request
    from fastapi import HTTPException

    def _make_jwt(exp: int) -> str:
        hdr = base64.urlsafe_b64encode(b'{"alg":"RS256"}').rstrip(b"=").decode()
        pay = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).rstrip(b"=").decode()
        return f"{hdr}.{pay}.sig"

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False

    ai_route.clear_oidc_token_cache()

    # 1. Local development: never calls metadata server, omits Authorization header
    seen_local = []

    def fake_local_urlopen(req, timeout=10):
        seen_local.append(req)
        assert "metadata.google.internal" not in req.full_url
        assert req.get_header("Authorization") is None
        assert req.get_header("X-internal-service-token") == "internal-secret-token"
        return _FakeResp(b'{"documents": []}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_local_urlopen)
    dev_settings = Settings(
        environment="development",
        ai_service_url="http://127.0.0.1:8090",
        ai_internal_token="internal-secret-token",
    )
    assert ai_route._call_ai_service(dev_settings, method="GET", path="/internal/v1/documents") == {"documents": []}
    assert len(seen_local) == 1

    # 2. Production: fetches OIDC ID token with exact audience, sends Bearer + X-Internal-Service-Token, and caches
    meta_calls = 0
    prod_token = _make_jwt(int(time.time()) + 3600)
    prod_url = "https://stockpilot-ai-service-abc-as.a.run.app"

    def fake_prod_urlopen(req, timeout=10):
        nonlocal meta_calls
        if "metadata.google.internal" in req.full_url:
            meta_calls += 1
            assert req.get_header("Metadata-flavor") == "Google"
            assert "audience=https%3A%2F%2Fstockpilot-ai-service-abc-as.a.run.app" in req.full_url
            return _FakeResp(prod_token.encode())
        assert req.full_url == f"{prod_url}/internal/v1/documents"
        assert req.get_header("Authorization") == f"Bearer {prod_token}"
        assert req.get_header("X-internal-service-token") == "internal-secret-token"
        return _FakeResp(b'{"documents": []}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_prod_urlopen)
    prod_settings = Settings(
        environment="production",
        ai_service_url=f"{prod_url}/",
        ai_internal_token="internal-secret-token",
    )
    ai_route._call_ai_service(prod_settings, method="GET", path="/internal/v1/documents")
    ai_route._call_ai_service(prod_settings, method="GET", path="/internal/v1/documents")
    assert meta_calls == 1  # Token served from cache on second request

    # 3. Metadata server failure fails closed with clean HTTP 503 (never calls AI service unauthenticated)
    ai_route.clear_oidc_token_cache()

    def fake_meta_fail(req, timeout=10):
        if "metadata.google.internal" in req.full_url:
            raise urllib.error.URLError("metadata unreachable")
        raise AssertionError("Must not call AI service without OIDC token in production")

    monkeypatch.setattr(urllib.request, "urlopen", fake_meta_fail)
    try:
        ai_route._call_ai_service(prod_settings, method="GET", path="/internal/v1/documents")
        raise AssertionError("Expected HTTPException(503)")
    except HTTPException as exc:
        assert exc.status_code == 503
        assert prod_token not in exc.detail
    finally:
        ai_route.clear_oidc_token_cache()


def test_ai_knowledge_registry_covers_all_four_documents():
    from app.services.document_storage_service import KNOWLEDGE_DOCUMENT_REGISTRY

    expected = {
        "SP-KB-01": ("01-stockpilot-system-overview.pdf", 30),
        "SP-KB-02": ("02-stockpilot-inventory-operations.pdf", 13),
        "SP-KB-03": ("03-stockpilot-administration-master-data-access-control.pdf", 11),
        "SP-KB-04": ("04-stockpilot-procurement-sales-order-management.pdf", 8),
    }
    assert set(KNOWLEDGE_DOCUMENT_REGISTRY.keys()) == set(expected.keys())
    for code, (filename, pages) in expected.items():
        spec = KNOWLEDGE_DOCUMENT_REGISTRY[code]
        assert spec.filename == filename
        assert spec.page_count == pages
        assert spec.scope == "GLOBAL"
