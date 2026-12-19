from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import User, UserSession
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def test_password_hashing_uses_argon2id_and_verifies() -> None:
    hashed = hash_password(TEST_ADMIN_PASSWORD)
    assert hashed != TEST_ADMIN_PASSWORD
    assert hashed.startswith("$argon2id$")
    assert verify_password(TEST_ADMIN_PASSWORD, hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("", hashed) is False


def test_seeded_user_password_is_hashed_not_plaintext(test_db_session: Session) -> None:
    user = test_db_session.execute(select(User).where(User.email == TEST_ADMIN_EMAIL)).scalar_one()
    assert user.password_hash != TEST_ADMIN_PASSWORD
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(TEST_ADMIN_PASSWORD, user.password_hash) is True


def test_successful_login_sets_httponly_cookie_and_returns_profile(
    client: TestClient, test_db_session: Session
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD, "remember_me": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == TEST_ADMIN_EMAIL
    assert body["user"]["company"]["name"] == "Northstar Test Logistics"
    assert "csrf_token" in body and len(body["csrf_token"]) > 16
    assert "password_hash" not in body["user"]

    set_cookie_headers = response.headers.get_list("set-cookie")
    session_cookie_header = next(h for h in set_cookie_headers if h.startswith("stockpilot_session="))
    assert "HttpOnly" in session_cookie_header
    assert "SameSite=lax" in session_cookie_header or "samesite=lax" in session_cookie_header.lower()

    # Raw cookie value must NOT be stored in the DB — only its SHA-256 hash
    raw_token = client.cookies.get("stockpilot_session")
    assert raw_token is not None
    stored_session = test_db_session.execute(select(UserSession)).scalar_one()
    assert stored_session.token_hash != raw_token
    assert stored_session.remember_me is True


def test_invalid_credentials_returns_401(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": "incorrect-password"},
    )
    assert response.status_code == 401
    assert "invalid" in response.json()["detail"].lower()


def test_missing_required_fields_returns_422(client: TestClient) -> None:
    missing_password = client.post("/api/v1/auth/login", json={"email": TEST_ADMIN_EMAIL})
    assert missing_password.status_code == 422

    missing_email = client.post("/api/v1/auth/login", json={"password": TEST_ADMIN_PASSWORD})
    assert missing_email.status_code == 422

    invalid_email = client.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email", "password": TEST_ADMIN_PASSWORD},
    )
    assert invalid_email.status_code == 422


def test_unauthenticated_access_to_protected_endpoint_returns_401(client: TestClient) -> None:
    me_response = client.get("/api/v1/auth/me")
    assert me_response.status_code == 401

    logout_response = client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 401


def test_logout_revokes_session_and_requires_csrf(client: TestClient) -> None:
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert login_response.status_code == 200
    csrf_token = login_response.json()["csrf_token"]

    # Confirm authenticated session works
    assert client.get("/api/v1/auth/me").status_code == 200

    # Logout without CSRF header must be rejected
    no_csrf = client.post("/api/v1/auth/logout")
    assert no_csrf.status_code == 403

    # Logout with valid CSRF header succeeds and revokes session
    logout_response = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert logout_response.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
