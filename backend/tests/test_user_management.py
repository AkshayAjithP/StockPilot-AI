from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.models import User, UserSession
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str = TEST_ADMIN_EMAIL, password: str = TEST_ADMIN_PASSWORD) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def test_unauthenticated_user_management_returns_401(client: TestClient) -> None:
    assert client.get("/api/v1/users").status_code == 401
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Test User",
                "email": "user@northstar-test.com",
                "password": "UserPass123",
                "role": "user",
            },
        ).status_code
        == 401
    )


def test_superadmin_lists_and_creates_users_without_exposing_password_hash(
    client: TestClient, test_db_session: Session
) -> None:
    csrf = _login(client)

    create_resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "  Jordan Lee  ",
            "email": "  Jordan.Lee@Northstar-Test.com  ",
            "password": "UserPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["full_name"] == "Jordan Lee"
    assert created["email"] == "jordan.lee@northstar-test.com"
    assert created["role"] == "user"
    assert created["is_active"] is True
    assert "password_hash" not in created
    assert "password" not in created

    # Stored password uses Argon2id
    db_user = test_db_session.execute(
        select(User).where(User.email == "jordan.lee@northstar-test.com")
    ).scalar_one()
    assert db_user.password_hash.startswith("$argon2id$")
    assert verify_password("UserPassword123", db_user.password_hash) is True

    list_resp = client.get("/api/v1/users")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 2
    assert all("password_hash" not in item for item in items)


def test_create_user_validation_and_duplicate_email(client: TestClient) -> None:
    csrf = _login(client)

    # Duplicate email -> 409
    dup = client.post(
        "/api/v1/users",
        json={
            "full_name": "Duplicate Admin",
            "email": TEST_ADMIN_EMAIL,
            "password": "ValidPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert dup.status_code == 409

    # Unsupported role -> 422
    bad_role = client.post(
        "/api/v1/users",
        json={
            "full_name": "Invalid Role",
            "email": "role@northstar-test.com",
            "password": "ValidPassword123",
            "role": "manager",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_role.status_code == 422

    # Weak password -> 422
    weak_pw = client.post(
        "/api/v1/users",
        json={
            "full_name": "Weak Pass",
            "email": "weak@northstar-test.com",
            "password": "short",
            "role": "user",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert weak_pw.status_code == 422

    # Blank name -> 422
    blank_name = client.post(
        "/api/v1/users",
        json={
            "full_name": "   ",
            "email": "blank@northstar-test.com",
            "password": "ValidPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert blank_name.status_code == 422


def test_regular_user_cannot_access_user_management_apis(client: TestClient) -> None:
    admin_csrf = _login(client)
    create_resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "Normal User",
            "email": "normal@northstar-test.com",
            "password": "UserPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert create_resp.status_code == 201
    user_id = create_resp.json()["id"]

    # Sign out superadmin and sign in as regular user
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})
    user_csrf = _login(client, "normal@northstar-test.com", "UserPassword123")

    assert client.get("/api/v1/users").status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Escalation Attempt",
                "email": "esc@northstar-test.com",
                "password": "UserPassword123",
                "role": "superadmin",
            },
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/users/{user_id}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )


def test_cannot_deactivate_self_superadmin_and_deactivation_revokes_user_sessions(
    client: TestClient, test_db_session: Session
) -> None:
    admin_csrf = _login(client)
    me = client.get("/api/v1/auth/me").json()["user"]

    # Self-deactivation must be rejected
    self_resp = client.patch(
        f"/api/v1/users/{me['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert self_resp.status_code == 400
    assert "cannot deactivate your own" in self_resp.json()["detail"].lower()

    # Create a normal user and verify deactivation revokes active sessions
    created = client.post(
        "/api/v1/users",
        json={
            "full_name": "Warehouse Staff",
            "email": "staff@northstar-test.com",
            "password": "StaffPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": admin_csrf},
    ).json()

    # Create an active session for that user
    staff_login = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@northstar-test.com", "password": "StaffPassword123"},
    )
    assert staff_login.status_code == 200
    staff_token = client.cookies.get("stockpilot_session")

    # Re-login as superadmin to deactivate staff user
    admin_csrf = _login(client)
    deactivate_resp = client.patch(
        f"/api/v1/users/{created['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["is_active"] is False

    # Staff user sessions are revoked in DB
    staff_sessions = (
        test_db_session.execute(
            select(UserSession).where(UserSession.user_id == User.id)
            .join(User, User.id == UserSession.user_id)
            .where(User.email == "staff@northstar-test.com")
        )
        .scalars()
        .all()
    )
    assert len(staff_sessions) >= 1
    assert all(s.revoked_at is not None for s in staff_sessions)
    assert staff_token is not None

    # Deactivated user cannot log in
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@northstar-test.com", "password": "StaffPassword123"},
    )
    assert blocked.status_code == 401

    # Reactivating allows login again
    reactivate_resp = client.patch(
        f"/api/v1/users/{created['id']}/status",
        json={"is_active": True},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert reactivate_resp.status_code == 200
    assert reactivate_resp.json()["is_active"] is True
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "staff@northstar-test.com", "password": "StaffPassword123"},
        ).status_code
        == 200
    )
