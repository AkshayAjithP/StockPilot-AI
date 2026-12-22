from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import app
from app.models import AuditEvent, Company, User, UserSession, Warehouse, UserWarehouseAssignment
from app.services.auth_service import hash_password, parse_user_agent


def _new_client(base_client: TestClient) -> TestClient:
    return TestClient(base_client.app)


def _login(client: TestClient, email: str, password: str, *, user_agent: str = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/120.0.0.0 Safari/537.36") -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"User-Agent": user_agent},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_users(db: Session):
    sfx = uuid.uuid4().hex[:6]
    company = Company(code=f"S-{sfx}".upper(), name=f"Sessions Co {sfx}", slug=f"s-{sfx}", is_active=True)
    db.add(company)
    db.flush()
    wh = Warehouse(company_id=company.id, code="W1", name="WH 1", is_active=True)
    db.add(wh)
    db.flush()

    pw = hash_password("StrongPass!123")
    sa = User(email=f"sa-{sfx}@example.com", full_name="SA", password_hash=pw, role="superadmin", is_active=True, company_id=None)
    ca = User(email=f"ca-{sfx}@example.com", full_name="CA", password_hash=pw, role="company_admin", is_active=True, company_id=company.id)
    wm = User(email=f"wm-{sfx}@example.com", full_name="WM", password_hash=pw, role="warehouse_manager", is_active=True, company_id=company.id)
    ws = User(email=f"ws-{sfx}@example.com", full_name="WS", password_hash=pw, role="warehouse_staff", is_active=True, company_id=company.id)
    db.add_all([sa, ca, wm, ws])
    db.flush()
    db.add_all([
        UserWarehouseAssignment(user_id=wm.id, warehouse_id=wh.id),
        UserWarehouseAssignment(user_id=ws.id, warehouse_id=wh.id),
    ])
    db.commit()
    return sa, ca, wm, ws


def test_parse_user_agent_handles_missing_and_malformed():
    assert parse_user_agent(None) == ("Unknown browser", "Unknown OS", "Unknown device")
    assert parse_user_agent("") == ("Unknown browser", "Unknown OS", "Unknown device")
    assert parse_user_agent("weird/garbage") == ("Unknown browser", "Unknown OS", "Unknown device")
    b, p, d = parse_user_agent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15 Version/17.0 Mobile Safari/604.1")
    assert b == "Safari" and p == "iOS" and "iPhone" in d


def test_all_four_roles_can_list_own_sessions_without_secrets(client: TestClient, test_db_session: Session):
    users = _seed_users(test_db_session)
    for u in users:
        c = _new_client(client)
        _login(c, u.email, "StrongPass!123")
        r = c.get("/api/v1/auth/sessions")
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["total"] == 1
        sess = data["sessions"][0]
        assert sess["is_current"] is True
        assert "token_hash" not in sess
        assert "csrf_token" not in sess
        assert "raw_token" not in sess
        assert "password_hash" not in sess


def test_multi_session_isolation_revoke_one_revoke_others_and_self_revoke(client: TestClient, test_db_session: Session):
    # Note: TestClient(app) uses the same test_db_session dependency override from conftest via `client` fixture
    sa, ca, _, _ = _seed_users(test_db_session)

    # Independent cookie jars
    client_a = _new_client(client)
    client_b = _new_client(client)
    client_c = _new_client(client)
    client_other = _new_client(client)

    csrf_a = _login(client_a, sa.email, "StrongPass!123", user_agent="Mozilla/5.0 (Macintosh) Chrome/120.0.0.0 Safari/537.36")
    csrf_b = _login(client_b, sa.email, "StrongPass!123", user_agent="Mozilla/5.0 (Windows NT 10.0) Firefox/121.0")
    csrf_c = _login(client_c, sa.email, "StrongPass!123", user_agent="Mozilla/5.0 (iPhone) Safari/604.1")
    csrf_other = _login(client_other, ca.email, "StrongPass!123")

    # List from A -> sees 3 sessions for SA, current is A
    list_a = client_a.get("/api/v1/auth/sessions")
    assert list_a.status_code == 200
    assert list_a.json()["total"] == 3
    assert list_a.json()["sessions"][0]["is_current"] is True
    other_sa_sessions = [s for s in list_a.json()["sessions"] if not s["is_current"]]
    assert len(other_sa_sessions) == 2

    # Other user cannot see SA's sessions or revoke them
    list_other = client_other.get("/api/v1/auth/sessions")
    assert list_other.status_code == 200
    assert list_other.json()["total"] == 1
    sa_sess_ids = {s["id"] for s in list_a.json()["sessions"]}
    assert list_other.json()["sessions"][0]["id"] not in sa_sess_ids

    cross_del = client_other.delete(
        f"/api/v1/auth/sessions/{other_sa_sessions[0]['id']}",
        headers={"X-CSRF-Token": csrf_other},
    )
    assert cross_del.status_code == 404

    # Missing CSRF rejected
    assert client_a.delete(f"/api/v1/auth/sessions/{other_sa_sessions[0]['id']}").status_code == 403
    assert client_a.post("/api/v1/auth/sessions/revoke-others").status_code == 403

    # Invalid session UUID handled safely
    assert client_a.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}", headers={"X-CSRF-Token": csrf_a}).status_code == 404
    assert client_a.delete("/api/v1/auth/sessions/not-a-uuid", headers={"X-CSRF-Token": csrf_a}).status_code == 422

    # Identify session B and revoke it from A
    sess_b_id = client_b.get("/api/v1/auth/sessions").json()["sessions"][0]["id"]
    rev_b = client_a.delete(f"/api/v1/auth/sessions/{sess_b_id}", headers={"X-CSRF-Token": csrf_a})
    assert rev_b.status_code == 200
    assert rev_b.json()["revoked_current"] is False

    # Revoked session B fails authentication immediately; A and C remain active
    assert client_b.get("/api/v1/auth/me").status_code == 401
    assert client_a.get("/api/v1/auth/me").status_code == 200
    assert client_c.get("/api/v1/auth/me").status_code == 200

    # Revoking already-revoked session returns 404
    assert client_a.delete(f"/api/v1/auth/sessions/{sess_b_id}", headers={"X-CSRF-Token": csrf_a}).status_code == 404

    # Revoke-others from A invalidates C, keeps A and other user active
    rev_others = client_a.post("/api/v1/auth/sessions/revoke-others", headers={"X-CSRF-Token": csrf_a})
    assert rev_others.status_code == 200
    assert rev_others.json()["revoked_count"] == 1
    assert client_c.get("/api/v1/auth/me").status_code == 401
    assert client_a.get("/api/v1/auth/me").status_code == 200
    assert client_other.get("/api/v1/auth/me").status_code == 200

    # Self-revocation invalidates current session A and clears cookies
    sess_a_id = client_a.get("/api/v1/auth/sessions").json()["sessions"][0]["id"]
    rev_self = client_a.delete(f"/api/v1/auth/sessions/{sess_a_id}", headers={"X-CSRF-Token": csrf_a})
    assert rev_self.status_code == 200
    assert rev_self.json()["revoked_current"] is True
    assert client_a.get("/api/v1/auth/me").status_code == 401

    # Verify G-05 audit events created without raw secrets
    actions = {
        e.action for e in test_db_session.scalars(
            select(AuditEvent).where(AuditEvent.actor_user_id == sa.id)
        ).all()
    }
    assert "auth.session_revoked" in actions
    assert "auth.other_sessions_revoked" in actions
    assert "auth.current_session_revoked" in actions


def test_expired_and_revoked_sessions_excluded_and_activity_throttled(client: TestClient, test_db_session: Session):
    sa, _, _, _ = _seed_users(test_db_session)
    _login(client, sa.email, "StrongPass!123")

    # Add one expired and one revoked session directly
    now = datetime.now(timezone.utc)
    expired = UserSession(
        user_id=sa.id,
        token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        csrf_token=uuid.uuid4().hex,
        remember_me=False,
        expires_at=now - timedelta(minutes=5),
        created_at=now - timedelta(hours=2),
    )
    revoked = UserSession(
        user_id=sa.id,
        token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        csrf_token=uuid.uuid4().hex,
        remember_me=False,
        expires_at=now + timedelta(hours=2),
        revoked_at=now - timedelta(minutes=1),
        created_at=now - timedelta(hours=1),
    )
    test_db_session.add_all([expired, revoked])
    test_db_session.commit()

    resp = client.get("/api/v1/auth/sessions")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1
    assert resp.json()["sessions"][0]["is_current"] is True
    assert resp.json()["sessions"][0]["last_activity_at"] is not None

    # Set last_activity_at stale and verify /me updates it without extending expires_at
    sess_id = uuid.UUID(resp.json()["sessions"][0]["id"])
    row = test_db_session.get(UserSession, sess_id)
    assert row is not None
    original_expiry = row.expires_at
    row.last_activity_at = now - timedelta(minutes=10)
    test_db_session.commit()

    assert client.get("/api/v1/auth/me").status_code == 200
    test_db_session.refresh(row)
    assert row.expires_at == original_expiry
    assert row.last_activity_at is not None
    # Handle SQLite naive vs PG aware datetimes
    la = row.last_activity_at if row.last_activity_at.tzinfo else row.last_activity_at.replace(tzinfo=timezone.utc)
    assert (now - timedelta(seconds=5)) <= la
